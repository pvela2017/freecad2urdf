"""Command: create a new `Joint` (with a fresh child `Link`) under a selected `Link`."""

from __future__ import annotations

import FreeCAD as fc
import FreeCADGui as fcgui

from ..objects.joint import make_joint
from ..resources import icon_path
from ..utils.fc_utils import recompute_robot_objects
from ._selection import selected_links


class NewJointCommand:
    """Create a `Joint` (with a new child `Link`) nested under the selected parent `Link`.

    v1 always creates a "fixed" joint; change `JointType` (and `Axis`,
    limits, etc.) afterwards in the property editor — see
    docs/architecture.md design decision #10 on why v1 favors the property
    editor over a custom task panel.
    """

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('joint.svg'),
            'MenuText': 'New Joint',
            'ToolTip': 'Create a fixed Joint (with a new child Link) under the selected Link.',
        }

    def IsActive(self) -> bool:
        return fc.ActiveDocument is not None and len(selected_links()) == 1

    def Activated(self) -> None:
        doc = fc.ActiveDocument
        parent = selected_links()[0]
        doc.openTransaction('Create Joint')
        joint = make_joint(doc, parent)
        doc.commitTransaction()
        recompute_robot_objects(doc, joint)


fcgui.addCommand('Freecad2Urdf_NewJoint', NewJointCommand())
