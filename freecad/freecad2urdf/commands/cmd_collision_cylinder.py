"""Command: create a cylinder collision shape anchored at a picked vertex or
coordinate-system object, sized and axis-oriented live in a Task Panel.

Axis (X/Y/Z, default Z) is a live in-panel choice rather than a fixed
Z-alignment, so no separate per-axis command files are needed.
"""

from __future__ import annotations

import FreeCADGui as fcgui

from ..resources import icon_path
from ..utils.geometry_utils import place_cylinder
from ._collision import CollisionPrimitiveCommandBase
from ._collision_task_panel import CollisionTaskPanelBase


class CollisionCylinderTaskPanel(CollisionTaskPanelBase):
    primitive_type = 'Part::Cylinder'
    object_name = 'CollisionCylinder'
    field_specs = [('Radius', 'Radius', 10.0), ('Height', 'Height', 10.0)]
    has_axis_choice = True

    def apply_dimensions(self, obj, anchor, values, axis):
        place_cylinder(obj, anchor, values['Radius'], values['Height'], axis=axis)


class CollisionCylinderCommand(CollisionPrimitiveCommandBase):
    action_label = 'cylinder'

    def make_task_panel(self, doc, anchor):
        return CollisionCylinderTaskPanel(doc, anchor)

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('collision_cylinder.svg'),
            'MenuText': 'Collision: Cylinder',
            'ToolTip': 'Create a cylinder collision shape anchored at a selected vertex or '
                       'coordinate-system object; size and orient it in the Task Panel.',
        }


fcgui.addCommand('Freecad2Urdf_CollisionCylinder', CollisionCylinderCommand())
