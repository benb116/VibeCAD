"""Can the machined parts be made: `./vibecad check machinability`, for parts with PROCESS "cnc-milled" or "cnc-turned".

Looks at each part's exact geometry (build/mechanical/<part>.step) against the machine shop's limits
(`[sourcing] machining_service`). Rules, by name:

    solid         the part is one solid
    size          it fits the shop's envelope (milled: bounding box; turned: diameter and length about the lathe axis)
    wall          walls are thick enough for the material (sampled, as for printed parts)
    hole-size     holes are not smaller than the shop drills
    hole-depth    holes are not too deep for their diameter
    corner        (milled) inside corners a rotating cutter cannot make sharp
    radius        (milled) inside radii are not smaller than the smallest cutter
    pocket-depth  (milled) rounded inside corners are not too deep for the cutter that makes them
    turned-shape  (turned) faces that are not round about the lathe axis, which need a second operation

It does not prove a part can be machined: it does not plan setups or check that a tool and its holder reach every
face, and a STEP file has no threads or tolerances to check.

`src/mechanical/checks.toml` (optional):

    [machinability]
    min_area_mm2 = 1.0          # a thin region smaller than this is a taper, not a wall

    [[machinability.accepted]]
    part = "bracket"            # required
    rule = "corner"             # required: one of the names above
    feature = "slot"            # optional: only findings inside this named feature
    reason = "the shop quoted EDM for this corner and we accept the price"
"""
from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..fab import capabilities
from .. import layout, mechanical
from . import wallthickness
from .. import params as params_mod
from ..config import Config
from ..report import Finding

NAME = "machinability"
RULES = ("solid", "size", "wall", "hole-size", "hole-depth", "corner", "radius", "pocket-depth", "turned-shape")
WARNINGS = ("wall", "hole-depth", "pocket-depth", "turned-shape")  # a shop may still take these, at a price
STEP_MM = 0.01  # how far off an edge or face the probes start
TOL = 1e-6
MIN_WALL_AREA_MM2 = 1.0


@dataclass
class Issue:
    rule: str
    detail: str  # completes "part <name> ..."
    at: tuple[float, float, float] | None = None
    size: float = 0.0  # how bad: the worst one of a rule is the one reported


class Solid:
    """Ray and face queries on one part."""

    def __init__(self, shape):
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector  # ty: ignore[missing-module-member]  # OCP ships without stubs for it

        self.shape = shape
        self.rays = IntCurvesFace_ShapeIntersector()
        self.rays.Load(shape.wrapped, TOL)

    def clear(self, start, direction) -> bool:
        """Nothing of the part lies from `start` onwards in `direction`."""
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt  # ty: ignore[missing-module-member]  # OCP ships without stubs for it

        line = gp_Lin(gp_Pnt(start.X, start.Y, start.Z), gp_Dir(direction.X, direction.Y, direction.Z))
        self.rays.Perform(line, TOL, 1e9)
        return self.rays.NbPnt() == 0

    def edges(self):
        """(edge, its two faces) for every edge between two different faces."""
        found: dict = {}
        for face in self.shape.faces():
            for edge in face.edges():
                faces = found.setdefault(edge, [])
                if face not in faces:  # a seam edge is in its one face twice
                    faces.append(face)
        for edge, faces in found.items():
            if len(faces) == 2:
                yield edge, faces


def _concave(point, tangent, faces, normals) -> bool:
    """The edge is an inside corner: walking from it into one face goes to the open side of the other."""
    inward = normals[0].cross(tangent).normalized()
    if faces[0].distance_to(point + inward * STEP_MM) > STEP_MM / 2:
        inward = -inward
    return inward.dot(normals[1]) > 0.09  # about 5 degrees: tangent faces are not a corner


def _sharp_corners(solid: Solid) -> list[Issue]:
    """Inside corners no end mill can leave sharp.

    An inside edge is fine when one of its faces can be the floor of a setup: flat, the other face not leaning over it,
    and the cutter able to come straight down to the edge. Where three or more inside edges meet, no direction serves
    all of them, so the corner is flagged whatever each edge says."""
    from build123d import GeomType

    bad: list[Issue] = []
    ends: dict[tuple, list] = {}
    for edge, faces in solid.edges():
        kinds = [f.geom_type for f in faces]
        if not any(k == GeomType.PLANE for k in kinds) or any(k not in (GeomType.PLANE, GeomType.CYLINDER) for k in kinds):
            continue
        mid = edge.position_at(0.5)
        normals = [f.normal_at(mid) for f in faces]
        if not _concave(mid, edge.tangent_at(0.5), faces, normals):
            continue
        if all(k == GeomType.PLANE for k in kinds):
            for t in (0.0, 1.0):
                p = edge.position_at(t)
                ends.setdefault((round(p.X, 3), round(p.Y, 3), round(p.Z, 3)), []).append(mid)
        samples = [edge.position_at(t) for t in (0.1, 0.5, 0.9)]
        for floor, wall in ((0, 1), (1, 0)):
            if kinds[floor] != GeomType.PLANE:
                continue
            down = normals[floor]
            if all(faces[wall].normal_at(p).dot(down) > -0.01 and
                   solid.clear(p + (faces[floor].normal_at(p) + faces[wall].normal_at(p)).normalized() * STEP_MM, down)
                   for p in samples):
                break
        else:
            bad.append(Issue("corner", "has a sharp inside corner no end mill can cut: give it a radius", tuple(mid), edge.length))
    for point, edges in ends.items():
        if len(edges) >= 3:
            bad.append(Issue("corner", "has three sharp inside edges meeting in a corner: at least one needs a radius", point, 0.0))
    return bad


@dataclass
class _Cylinder:
    """A concave cylindrical face: part of a hole, or a rounded inside corner."""
    radius: float
    origin: Any  # a point on the axis (build123d Vector)
    axis: Any
    angle: float
    lo: float  # extent along the axis
    hi: float
    point: Any  # on the surface
    normal: Any  # outward from the material, at `point`


def _concave_cylinders(solid: Solid) -> list[_Cylinder]:
    from build123d import GeomType, Vector
    from OCP.BRepAdaptor import BRepAdaptor_Surface  # ty: ignore[missing-module-member]  # OCP ships without stubs for it
    from OCP.BRepTools import BRepTools  # ty: ignore[missing-module-member]  # OCP ships without stubs for it

    out = []
    for face in solid.shape.faces():
        if face.geom_type != GeomType.CYLINDER:
            continue
        surface = BRepAdaptor_Surface(face.wrapped)
        cylinder = surface.Cylinder()
        loc, d = cylinder.Axis().Location(), cylinder.Axis().Direction()
        origin, axis = Vector(loc.X(), loc.Y(), loc.Z()), Vector(d.X(), d.Y(), d.Z())
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face.wrapped)
        p = surface.Value((u0 + u1) / 2, (v0 + v1) / 2)
        point = Vector(p.X(), p.Y(), p.Z())
        normal = face.normal_at(point)
        to_axis = origin + axis * (point - origin).dot(axis) - point
        if normal.dot(to_axis) <= 0:
            continue  # a boss or an outside round
        # one direction and one origin per axis line, so the faces of one hole group together
        if (round(axis.X, 6), round(axis.Y, 6), round(axis.Z, 6)) < (0, 0, 0):
            axis, v0, v1 = -axis, -v1, -v0
        base = origin - axis * origin.dot(axis)
        start = origin.dot(axis)
        out.append(_Cylinder(cylinder.Radius(), base, axis, u1 - u0, start + v0, start + v1, point, normal))
    return out


@dataclass
class Round:
    """A hole, or a rounded inside corner: the concave faces sharing one axis and radius."""
    radius: float
    depth: float
    hole: bool  # goes all the way round
    at: tuple[float, float, float]
    faces: list


def round_features(solid: Solid) -> list[Round]:
    groups: dict[tuple, list[_Cylinder]] = {}
    for c in _concave_cylinders(solid):
        key = tuple(round(x, 3) for x in (c.radius, *c.origin, *c.axis))
        groups.setdefault(key, []).append(c)
    return [Round(faces[0].radius, max(f.hi for f in faces) - min(f.lo for f in faces),
                  sum(f.angle for f in faces) >= math.radians(350), tuple(faces[0].point), faces) for faces in groups.values()]


def _round_issues(solid: Solid, limits, milled: bool) -> list[Issue]:
    out: list[Issue] = []
    for feature in round_features(solid):
        c = feature.faces[0]
        d = 2 * c.radius
        depth, at = feature.depth, feature.at
        if feature.hole:
            if d < limits.min_hole_mm - TOL:
                out.append(Issue("hole-size", f"has a {d:.2f} mm hole, smaller than {limits.min_hole_mm:g} mm", at, limits.min_hole_mm - d))
            if depth / d > limits.max_hole_depth_ratio + TOL:
                out.append(Issue("hole-depth", f"has a {d:.2f} mm hole {depth:.1f} mm deep ({depth / d:.1f} diameters, "
                                 f"limit {limits.max_hole_depth_ratio:g})", at, depth / d))
        elif milled:
            if c.radius < limits.min_internal_radius_mm - TOL:
                out.append(Issue("radius", f"has an inside radius of {c.radius:.2f} mm, below {limits.min_internal_radius_mm:g} mm",
                                 at, limits.min_internal_radius_mm - c.radius))
            # A rounded corner of a pocket (walled in across from its surface), with the cutter coming along its axis.
            # An open groove is cut from the side, so its length does not matter.
            off = c.point + c.normal * STEP_MM
            if (depth / d > limits.max_pocket_depth_ratio + TOL and not solid.clear(off, c.normal)
                    and (solid.clear(off, c.axis) or solid.clear(off, -c.axis))):
                out.append(Issue("pocket-depth", f"has a {depth:.1f} mm deep inside corner of radius {c.radius:.2f} mm "
                                 f"({depth / d:.1f} cutter diameters, limit {limits.max_pocket_depth_ratio:g})", at, depth / d))
    return out


def _lathe_axis(shape):
    """(origin, direction) of the axis most of the round surface turns about, or None."""
    from build123d import GeomType, Vector
    from OCP.BRepAdaptor import BRepAdaptor_Surface  # ty: ignore[missing-module-member]  # OCP ships without stubs for it

    areas: dict[tuple, float] = {}
    axes: dict[tuple, tuple] = {}
    for face in shape.faces():
        if face.geom_type not in (GeomType.CYLINDER, GeomType.CONE):
            continue
        surface = BRepAdaptor_Surface(face.wrapped)
        ax = (surface.Cylinder() if face.geom_type == GeomType.CYLINDER else surface.Cone()).Axis()
        o = Vector(ax.Location().X(), ax.Location().Y(), ax.Location().Z())
        d = Vector(ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z())
        if (round(d.X, 6), round(d.Y, 6), round(d.Z, 6)) < (0, 0, 0):
            d = -d
        o = o - d * o.dot(d)
        key = tuple(round(x, 3) for x in (*o, *d))
        areas[key] = areas.get(key, 0.0) + face.area
        axes[key] = (o, d)
    return axes[max(areas, key=areas.__getitem__)] if areas else None


def _off_axis_faces(shape, origin, axis) -> list:
    """Faces a lathe cannot make about this axis: flats along it, cross holes, freeform surfaces."""
    from build123d import GeomType, Vector
    from OCP.BRepAdaptor import BRepAdaptor_Surface  # ty: ignore[missing-module-member]  # OCP ships without stubs for it

    def on_axis(p) -> bool:
        return (p - origin).cross(axis).length < 1e-3

    def parallel(d) -> bool:
        return d.cross(axis).length < 1e-4

    out = []
    for face in shape.faces():
        kind = face.geom_type
        surface = BRepAdaptor_Surface(face.wrapped)
        if kind == GeomType.PLANE:
            ok = parallel(face.normal_at(face.center()))
        elif kind in (GeomType.CYLINDER, GeomType.CONE, GeomType.TORUS):
            solid = surface.Cylinder() if kind == GeomType.CYLINDER else surface.Cone() if kind == GeomType.CONE else surface.Torus()
            ax = solid.Axis()
            o = Vector(ax.Location().X(), ax.Location().Y(), ax.Location().Z())
            d = Vector(ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z())
            ok = parallel(d) and on_axis(o)
        elif kind == GeomType.SPHERE:
            c = surface.Sphere().Location()
            ok = on_axis(Vector(c.X(), c.Y(), c.Z()))
        else:
            ok = False  # includes revolved splines, which a lathe can make: accept the finding with a reason
        if not ok:
            out.append(face)
    return out


def _turned(shape, limits) -> list[Issue]:
    found = _lathe_axis(shape)
    if found is None:
        return [Issue("turned-shape", 'has no round surface: is it really turned, or should PROCESS be "cnc-milled"?')]
    origin, axis = found
    vertices = shape.tessellate(0.01)[0]
    along = [(v - origin).dot(axis) for v in vertices]
    diameter = 2 * max((v - origin).cross(axis).length for v in vertices)
    length = max(along) - min(along)
    out: list[Issue] = []
    if limits.max_diameter_mm and diameter > limits.max_diameter_mm + TOL:
        out.append(Issue("size", f"is {diameter:.1f} mm in diameter, above {limits.max_diameter_mm:g} mm", size=diameter))
    if limits.max_length_mm and length > limits.max_length_mm + TOL:
        out.append(Issue("size", f"is {length:.1f} mm long, above {limits.max_length_mm:g} mm", size=length))
    off = _off_axis_faces(shape, origin, axis)
    if off:
        biggest = max(off, key=lambda f: f.area)
        out.append(Issue("turned-shape", f"has {len(off)} face(s) that are not round about the lathe axis (flats, cross holes): "
                         "they need a second operation", tuple(biggest.center()), float(len(off))))
    return out


def part_issues(shape, process: str, limits) -> list[Issue]:
    """Everything wrong with one machined shape, apart from its walls (those are sampled from the mesh)."""
    n = len(shape.solids())
    if n != 1:
        return [Issue("solid", f"is {n} solids; a machined part is one piece")]
    solid = Solid(shape)
    milled = process == mechanical.MILLED
    out = _round_issues(solid, limits, milled)
    if not milled:
        return out + _turned(shape, limits)
    out += _sharp_corners(solid)
    if limits.max_size_mm:
        box = shape.bounding_box().size
        if any(a > b + TOL for a, b in zip(sorted((box.X, box.Y, box.Z)), sorted(limits.max_size_mm))):
            out.append(Issue("size", f"is {box.X:.1f} x {box.Y:.1f} x {box.Z:.1f} mm and does not fit "
                             f"{' x '.join(f'{v:g}' for v in limits.max_size_mm)} mm"))
    return out


def _wall_params(root: Path):
    def walk(d: dict, prefix: str = ""):
        for k, v in d.items():
            if isinstance(v, dict):
                yield from walk(v, f"{prefix}{k}.")
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and k.endswith("machined_wall_mm"):
                yield f"{prefix}{k}", float(v)

    yield from walk(params_mod.load(root).to_dict())


def check(root: Path, cfg: Config) -> list[Finding]:
    files = mechanical.files_made_by(root, *mechanical.MACHINED)
    if not files:
        return []
    try:
        cap, limits = capabilities.machining(cfg)
    except capabilities.CapabilityError as e:
        return [Finding(NAME, str(e))]
    out: list[Finding] = []
    if not cap.verified and not cfg.sourcing.machining_limits.model_dump(exclude_none=True):
        out.append(Finding(NAME, f"{cap.vendor}'s machining limits are unverified (.vibecad/capabilities/{cap.name}.toml, as of "
                           f"{cap.as_of}): compare them with {cap.source} or override them in [sourcing.machining_limits] in project.toml",
                           severity="warning"))
    min_metal = min(m.min_wall_mm for m in limits.values())
    for key, v in _wall_params(root):
        if v < min_metal:
            out.append(Finding(NAME, f"params {key} = {v:g} mm is thinner than {cap.vendor}'s minimum machined wall of {min_metal:g} mm"))

    f_toml = layout.mechanical(root) / "checks.toml"
    settings = tomllib.loads(f_toml.read_text()).get(NAME, {}) if f_toml.exists() else {}
    accepted = settings.get("accepted", [])
    used = [False] * len(accepted)
    for i, a in enumerate(accepted):
        if not a.get("part") or a.get("rule") not in RULES or not a.get("reason"):
            out.append(Finding(NAME, f"src/mechanical/checks.toml: accepted machining finding #{i + 1} needs a part, a reason and a rule "
                               f"({', '.join(RULES)})", "warning"))
            used[i] = True  # already reported

    from build123d import import_step

    for f in files:
        name, rel = f.stem, f.relative_to(root).as_posix()
        spec = mechanical.read_spec(f)
        step, stl = (root / "build" / "mechanical" / f"{name}.{ext}" for ext in ("step", "stl"))
        if not step.exists():
            out.append(Finding(NAME, f"part {name} is not built, so it was not checked: run ./vibecad mechanical", "warning", rel))
            continue
        lim = limits[spec.process]
        issues = part_issues(import_step(str(step)), spec.process, lim)
        if stl.exists():
            wall = lim.min_wall_plastic_mm if spec.family in mechanical.PLASTICS else lim.min_wall_mm
            issues += [Issue("wall", f"is {r.thickness:.2f} mm thick over {r.area:.1f} mm2, below {wall:g} mm for {spec.material}",
                             r.at, wall - r.thickness)
                       for r in wallthickness.measure(wallthickness.read_stl(stl), wall,
                                                      min_area=float(settings.get("min_area_mm2", MIN_WALL_AREA_MM2)))]
        if not issues:
            continue
        boxes = wallthickness.feature_boxes(root, name)
        remaining: dict[str, list[tuple[Issue, str | None]]] = {}
        for issue in issues:
            feature = wallthickness.inside(boxes, issue.at) if issue.at else None
            hit = next((i for i, a in enumerate(accepted) if a.get("part") == name and a.get("rule") == issue.rule and a.get("reason")
                        and (not a.get("feature") or a["feature"] == feature)), None)
            if hit is None:
                remaining.setdefault(issue.rule, []).append((issue, feature))
            else:
                used[hit] = True
        for rule, found in remaining.items():
            worst, feature = max(found, key=lambda x: x[0].size)
            where = f" at ({worst.at[0]:.1f}, {worst.at[1]:.1f}, {worst.at[2]:.1f}) mm" if worst.at else ""
            where += f" in feature {name}.{feature}" if feature else ""
            more = f"; {len(found) - 1} more like it" if len(found) > 1 else ""
            out.append(Finding(NAME, f"part {name} {worst.detail}{where}{more} [rule {rule}]",
                               "warning" if rule in WARNINGS else "error", rel))
    for i, a in enumerate(accepted):
        if not used[i]:
            out.append(Finding(NAME, f"src/mechanical/checks.toml: accepted {a['rule']} finding in {a['part']} matched nothing; remove it", "warning"))
    return out
