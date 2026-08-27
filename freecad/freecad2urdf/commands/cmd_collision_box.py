"""Command: create a box collision shape anchored at a picked vertex or
coordinate-system object, sized live in a Task Panel.
"""

from __future__ import annotations

import FreeCADGui as fcgui

from ..resources import icon_path
from ..utils.geometry_utils import place_box
from ._collision import CollisionPrimitiveCommandBase
from ._collision_task_panel import CollisionTaskPanelBase


class CollisionBoxTaskPanel(CollisionTaskPanelBase):
    primitive_type = 'Part::Box'
    object_name = 'CollisionBox'
    field_specs = [('Length', 'Length', 10.0), ('Width', 'Width', 10.0), ('Height', 'Height', 10.0)]

    def apply_dimensions(self, obj, anchor, values, axis):
        place_box(obj, anchor, values['Length'], values['Width'], values['Height'])


class CollisionBoxCommand(CollisionPrimitiveCommandBase):
    action_label = 'box'

    def make_task_panel(self, doc, anchor):
        return CollisionBoxTaskPanel(doc, anchor)

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('collision_box.svg'),
            'MenuText': 'Collision: Box',
            'ToolTip': 'Create a box collision shape anchored at a selected vertex or '
                       'coordinate-system object; size it in the Task Panel.',
        }


fcgui.addCommand('Freecad2Urdf_CollisionBox', CollisionBoxCommand())
