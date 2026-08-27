"""Command: set a Link's identity from a selected assembly part.

The user selects exactly one of this workbench's own `Link` objects and
exactly one other object (typically a part/body from a FreeCAD Assembly), in
either order. The selected part's `Label` is copied into the `Link`'s
`Label`/`Label2`/`LinkName`, and the part itself is assigned as both the
`Link`'s `Visual` and `Collision` geometry — a one-shot bulk assignment for
the common case of "this Link *is* that part," rather than setting
Visual/Collision/naming one at a time via the Data tab.
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc
import FreeCADGui as fcgui

from ..resources import icon_path
from ..utils.fc_utils import is_joint, is_link, is_robot, recompute_robot_objects
from ._selection import report_error, selected_links, selected_objects

DocumentObject = Any


def set_link(link: DocumentObject, part: DocumentObject) -> None:
    """Set `link`'s identity and geometry from `part`.

    Pure orchestration, independent of GUI selection state: does not open or
    commit a document transaction itself (the caller owns that). Always
    overwrites `link.Label`, `link.Label2`, `link.LinkName`, `link.Visual`,
    and `link.Collision` unconditionally with/to `part` - there are no
    preconditions to check here, unlike `set_joint_origin()`.
    """
    label = part.Label
    link.Label = label
    link.Label2 = label
    link.LinkName = label
    link.Visual = part
    link.Collision = part


class SetLinkCommand:
    """Set the selected Link's Label/Label2/LinkName/Visual/Collision from a selected part.

    Select exactly one Link and exactly one other object (the assembly part),
    in either order.
    """

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('set_link.svg'),
            'MenuText': 'Set Link',
            'ToolTip': (
                'Copy a selected assembly part\'s Label into a Link\'s Label/Label2/'
                'Link Name and assign it as that Link\'s Visual and Collision.'
            ),
        }

    def IsActive(self) -> bool:
        return fc.ActiveDocument is not None

    def Activated(self) -> None:
        selection = selected_objects()
        robot_links = selected_links()
        other_objects = [
            obj for obj in selection
            if not is_link(obj) and not is_joint(obj) and not is_robot(obj)
        ]
        if len(selection) != 2 or len(robot_links) != 1 or len(other_objects) != 1:
            report_error('Set Link: select exactly one Robot Link and exactly one assembly part.')
            return
        robot_link, other_object = robot_links[0], other_objects[0]
        doc = fc.ActiveDocument
        doc.openTransaction('Set Link')
        try:
            set_link(robot_link, other_object)
        except ValueError as exc:
            doc.abortTransaction()
            report_error(f'Set Link: {exc}')
            return
        doc.commitTransaction()
        recompute_robot_objects(doc, robot_link)


fcgui.addCommand('Freecad2Urdf_SetLink', SetLinkCommand())
