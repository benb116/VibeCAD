# Skeleton: shared reference geometry

Example for `src/mechanical/skeleton.py` and a part that reads it. The pattern and when to use it are in `SKILL.md`.

```python
# src/mechanical/skeleton.py
from dataclasses import dataclass
from functools import cache
from build123d import Location, Plane, Polyline, Pos, Wire
import params

@dataclass(frozen=True)
class Skeleton:
    split: Plane            # parting plane between base and lid
    profile: Wire           # outer plan outline, shared by base, lid and gasket
    usb: Location           # connector axis, shared by the cutout and the board

@cache
def skeleton() -> Skeleton:
    w, d = params.enclosure.width_mm, params.enclosure.depth_mm
    z = params.enclosure.split_height_mm
    profile = Polyline((-w/2, -d/2), (w/2, -d/2), (w/2, d/2), (-w/2, d/2), close=True)
    return Skeleton(Plane.XY.offset(z), profile, Pos(w/2, 0, z/2))

# src/mechanical/parts/lid.py
from skeleton import skeleton

def build():
    s = skeleton()
    # extrude s.profile from s.split; cut the connector at s.usb
```
