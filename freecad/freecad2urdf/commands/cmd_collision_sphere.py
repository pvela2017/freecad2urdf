"""Command: create a sphere collision shape anchored at a picked vertex or
coordinate-system object, sized live in a Task Panel.
"""

from __future__ import annotations

import FreeCADGui as fcgui

from ..resources import icon_path
from ..utils.geometry_utils import place_sphere
from ._collision import CollisionPrimitiveCommandBase
from ._collision_task_panel import CollisionTaskPanelBase


class CollisionSphereTaskPanel(CollisionTaskPanelBase):
    primitive_type = 'Part::Sphere'
    object_name = 'CollisionSphere'
    field_specs = [('Radius', 'Radius', 10.0)]

    def apply_dimensions(self, obj, anchor, values, axis):
        place_sphere(obj, anchor, values['Radius'])


class CollisionSphereCommand(CollisionPrimitiveCommandBase):
    action_label = 'sphere'

    def make_task_panel(self, doc, anchor):
        return CollisionSphereTaskPanel(doc, anchor)

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('collision_sphere.svg'),
            'MenuText': 'Collision: Sphere',
            'ToolTip': 'Create a sphere collision shape anchored at a selected vertex or '
                       'coordinate-system object; size it in the Task Panel.',
        }


fcgui.addCommand('Freecad2Urdf_CollisionSphere', CollisionSphereCommand())
