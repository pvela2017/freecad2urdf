"""Command: create a new `Robot` container object."""

from __future__ import annotations

import FreeCAD as fc
import FreeCADGui as fcgui

from ..objects.robot import make_robot
from ..resources import icon_path
from ..utils.fc_utils import recompute_robot_objects


class NewRobotCommand:
    """Create a `Robot` object in the active document."""

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('robot.svg'),
            'MenuText': 'New Robot',
            'ToolTip': 'Create a Robot container to hold Links and Joints.',
        }

    def IsActive(self) -> bool:
        return fc.ActiveDocument is not None

    def Activated(self) -> None:
        doc = fc.ActiveDocument
        doc.openTransaction('Create Robot')
        robot = make_robot(doc)
        doc.commitTransaction()
        recompute_robot_objects(doc, robot)


fcgui.addCommand('Freecad2Urdf_NewRobot', NewRobotCommand())
