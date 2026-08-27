"""Point-anchored collision primitives (box/cylinder/sphere).

v1 sizes and places collision primitives from a single picked anchor point
(a vertex or a coordinate-system object's origin) plus dimensions entered by
the user in a Task Panel, rather than deriving them from a source shape's
bounding box. These helpers are pure placement/sizing setters: they take an
*already-created* FreeCAD object and mutate its dimension properties and
`Placement` in place - no `doc.addObject`, no bounding box, no source shape
involved. Object creation and the picking/UI flow live in
`commands/_collision.py` and `commands/_collision_task_panel.py`.
"""

from __future__ import annotations

from typing import Any, Literal

import FreeCAD as fc

DocumentObject = Any
Axis = Literal['x', 'y', 'z']

_AXIS_ROTATION = {
    'z': fc.Rotation(),
    'x': fc.Rotation(fc.Vector(0, 1, 0), 90),
    'y': fc.Rotation(fc.Vector(1, 0, 0), -90),
}


def place_box(
        box: DocumentObject,
        anchor: fc.Vector,
        length: float,
        width: float,
        height: float,
) -> None:
    """Size `box` and corner-anchor it at `anchor`, growing +X/+Y/+Z (mirrors
    the old bbox-corner convention, just anchored at a picked point now).
    """
    box.Length, box.Width, box.Height = length, width, height
    box.Placement = fc.Placement(anchor, fc.Rotation())


def place_cylinder(
        cylinder: DocumentObject,
        anchor: fc.Vector,
        radius: float,
        height: float,
        axis: Axis = 'z',
) -> None:
    """Size `cylinder` and place its base-center at `anchor`, extruding along `axis`."""
    cylinder.Radius = radius
    cylinder.Height = height
    cylinder.Placement = fc.Placement(anchor, _AXIS_ROTATION[axis])


def place_sphere(sphere: DocumentObject, anchor: fc.Vector, radius: float) -> None:
    """Size `sphere` and center it at `anchor`."""
    sphere.Radius = radius
    sphere.Placement = fc.Placement(anchor, fc.Rotation())
