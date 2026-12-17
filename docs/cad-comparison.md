# Mechanical CAD: build123d vs FreeCAD

The maintainer's question: build123d worked well on the prototype project (a small part family, tightly linked to the PCB), but will it hold up for larger assemblies and complex geometry, where FreeCAD may be stronger but less Git-friendly? This compares the two for this platform and proposes options. **Not decided:** the recommendation at the end is a starting point for discussion.

Versions considered: build123d 0.14 (Dec 2026), FreeCAD 1.1 (Mar 2026). Both sit on the same geometry kernel, OpenCASCADE, so the solids they can make, and their STEP output, are broadly equivalent. The difference is in how a model is authored, stored, reviewed and assembled.

## Side by side

| | build123d | FreeCAD |
| --- | --- | --- |
| **Source format** | Python files. Plain text, diff and merge like any code. | `.FCStd`: a zip of XML plus binary BREP shape caches. Opaque to Git without extra tooling. |
| **Git diffs** | Line diffs of the script show intent ("hole moved from 4 to 5 mm"). Geometry diffs still need renders or a STEP diff. | No useful text diff out of the box. Community tools (GitCAD's unzip-on-commit filter, the History workbench added in 2026) make it workable but not seamless; merges of two branches that both edited one model are effectively manual. |
| **Parameters** | Python constants or an imported file. Trivial to share with the PCB and firmware. | Spreadsheet workbench or VarSets, driven by expressions. Loading an external parameter file needs a small macro, run in the GUI or headless. |
| **CI / headless** | `pip install build123d`, run the script. Fast to set up; the prototype project cached the venv. | `freecadcmd` (or the AppImage) runs Python headless and can recompute and export. Heavier: a large package, and some workbenches assume a GUI. Workable in a container. |
| **Claude Code authoring** | Excellent: it writes and edits Python, runs it, reads the errors and the check output. | Possible through the Python API or by scripting the document, but Claude can't easily "see" a GUI-built feature tree, and edits to a GUI-made model by script are fragile. |
| **Interactive modelling** | None: you edit code and look at a viewer (OCP CAD Viewer in VS Code). Sketch-heavy, freeform or fiddly geometry is slow to author this way. | Full GUI: sketcher with constraints, Part Design, surfacing, sheet metal, fillets picked by clicking. Much faster for a human doing exploratory or organic shapes. |
| **Assemblies** | Joints (rigid, revolute, linear, cylindrical, ball) and a `Compound` tree; positions are computed in code. Fine for tens of parts. No solver, no interactive moving of parts, and every run rebuilds every part from scratch unless you cache STEP exports yourself. | Built-in Assembly workbench (since 1.0, improved in 1.1) with a constraint solver, exploded views, BOMs, and links to parts in other files. Better suited to hundreds of parts, sub-assemblies and purchased-part STEPs. |
| **Large / complex geometry** | Rebuild time grows with the model; there's no parametric history cache. Complex fillets and lofts hit the same OCCT limits as FreeCAD, but debugging them is code-only. | Recompute only what changed. Topological naming mitigation (1.0) makes edits less likely to break downstream features. Still OCCT, so the same failure modes, but visible in a GUI. |
| **Human review and editing** | Weak: reviewing means reading code and running a viewer (OCP CAD Viewer). Hard to tell which line made which feature; no click-to-edit. This was the main pain on the prototype project. Mitigations: named features, design-intent notes, editable parameters, a web viewer, comments anchored to geometry. | Strong: the feature tree shows how a part was built, and anyone can click a feature and change it. But a change made in the GUI isn't easy for Claude to review or redo. |
| **Drawings** | Basic 2D projection to SVG/DXF; manual dimensioning in code. | TechDraw: proper dimensioned drawings, title blocks, section views. |
| **Simulation / other** | Little built in. | FEM, CAM (Path), sheet metal unfold, and the KiCad StepUp workbench, which pushes and pulls the board outline and parts between KiCad and FreeCAD. |
| **Ecosystem risk** | Smaller community, one main maintainer, fast-moving API (0.x). | Large, long-lived project with a foundation behind it. |

## Where each one hurts

**build123d** hurts when the shape is easier to draw than to describe (ergonomic housings, organic surfaces), when an assembly gets large enough that rebuilding every part on every run is slow, when someone needs proper fabrication drawings, and when a collaborator doesn't write Python.

**FreeCAD** hurts at exactly the things this platform is about: reviewing a change in a PR, merging parallel work, driving everything from one parameter file, and letting Claude author changes reliably. A FreeCAD model edited by two branches is a binary merge conflict.

## Options

### A. build123d only

Everything mechanical is Python. Best Git story and best fit with Claude Code. Purchased parts come in as STEP files. Mitigate scale by caching each part's STEP keyed on a hash of its source and parameters, and by keeping one file per part or sub-assembly. Risk: hits a wall on complex geometry, large assemblies or drawings, and shuts out GUI-first engineers.

### B. FreeCAD only

Native GUI modelling, assemblies and drawings. Git integration through an unzip filter (GitCAD-style) or saving models as uncompressed folders, plus CI that opens each file headless and exports STEP, renders and drawings. Parameters loaded from the shared file by a macro. Risk: diffs and merges stay weak, and Claude's ability to make changes is limited.

### C. Hybrid: code for linked parts, GUI for the rest, STEP as the interface

- **build123d** for parts that are driven by shared parameters (enclosures around the PCB, brackets, mounts, anything whose dimensions come from another domain) and for checks (fit, clearance, interference) that run in CI on any geometry.
- **FreeCAD** for freeform or sketch-heavy parts, large top-level assemblies, and drawings. FreeCAD reads the shared parameter file through a macro, and imports the build123d parts and the board as linked STEP files.
- **STEP is the contract between them.** CI builds each build123d part to STEP, recomputes each FreeCAD file headless and exports it to STEP, then runs the assembly-level checks and diffs on the STEP files. So the diff bot, interference checks and release packaging don't care which tool made a part.

Cost: two toolchains to install in CI and to explain in the docs, and a rule for which parts go where.

### D. Backend as a per-project choice (the pluggable principle)

The template supports both A and B as first-class options, chosen when a project is created, and C as their combination. What makes this cheap is the same STEP contract as C: everything downstream of "build the parts" (checks, diffs, renders, release) works on STEP exports, so the only backend-specific pieces are the build step and the parameter import.

## The review problem

The maintainer's experience on the prototype project: once Claude had built a design in build123d, going back to review and change it by hand was hard. This is the strongest argument for FreeCAD, and the platform has to answer it either way:

- **For build123d:** a review layer on top of the code. Each part file starts with a design-intent note and a list of named features and the parameters that drive them. The PR shows a 3D viewer link and Claude's walkthrough of what changed. Comments anchored to a face or feature go to Claude as change requests. Changes are requested from Claude, in review comments or a session; the engineer can still edit the code or parameters directly, and open the STEP in FreeCAD to measure and inspect.
- **For FreeCAD:** the GUI is the review tool, and people can edit directly. The gap is the other direction: Claude needs to understand GUI-made changes from a diff, which the unzip-on-commit tools only partly solve.
- **Hybrid** puts each part where the engineer is most likely to want to edit it: parameter-driven parts in code, hand-shaped parts in FreeCAD.

## Recommendation

**Decided (maintainer, 2026-12-11): default to build123d for now.** The rest of this section is the reasoning, and the path to FreeCAD support.

Build the template around **D**, with the STEP contract at its core, and start the dogfood project on **build123d** (or hybrid C if its geometry calls for it). Reasons:

- It matches the principle that the engineer picks the tool, and it doesn't stake the platform on either tool's weaknesses.
- The things that make the platform valuable (parameter links, checks, visual diffs, releases) are built once, on STEP, instead of once per tool.
- build123d first, because it exercises the parts of the platform that matter most (text diffs, Claude authoring, parameters shared with the PCB) and the dogfood project will show where it runs out. FreeCAD support can be proven on the first part that really needs it, rather than up front.

It also means building the review layer (viewer, named features, anchored comments) early, since it's what makes a code-first design reviewable by a person, and it helps FreeCAD projects too.

What would change this: if the dogfood project is a large assembly from the start (a robot arm, say), FreeCAD's assembly workbench may earn its place on day one.

## Experiments worth running before committing

1. **Scale test:** a 50–100 part build123d assembly with per-part STEP caching. Measure cold and cached CI times.
2. **FreeCAD in CI:** headless recompute and STEP/PNG export of an assembly in a container. Measure image size, time, and failure modes.
3. **FreeCAD diffs:** try an unzip-on-commit filter and the History workbench on a real edit; see what a PR shows and whether a two-branch edit can be merged.
4. **Round trip:** a FreeCAD part that reads the shared parameter file headless, rebuilt in CI when a parameter changes.
5. **Review test:** have the engineer review and change a Claude-built build123d part with only the review layer (viewer, intent note, parameters), then the same part rebuilt in FreeCAD. Which felt like engineering, and which felt like reading code?
6. **Geometry diff:** green/red volume diff of two STEP versions from each backend.

## Sources

- [build123d on PyPI](https://pypi.org/p/build123d) and [assemblies docs](https://build123d.readthedocs.io/en/latest/assemblies.html)
- [FreeCAD 1.1 release](https://blog.freecad.org/2026/03/25/freecad-version-1-1-released/)
- [FCStd file format](https://wiki.freecad.org/File_Format_FCStd)
- [GitCAD](https://github.com/MikeOpsGit/GitCAD)
- [History workbench (FreeCAD blog, Aug 2026)](https://blog.freecad.org/2026/08/28/history-workbench-brings-git-powered-file-versioning-to-freecad/)
