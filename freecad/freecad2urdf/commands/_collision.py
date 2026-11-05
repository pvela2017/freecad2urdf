"""Shared base command for "Collision Box/Cylinder/Sphere": resolve a single
anchor point from the current selection (a picked vertex, or a whole
non-Link "LCS-style" object), then hand off to a Task Panel that lets the
user size and preview the primitive live before committing it.

This only creates the primitive object anchored at that point - attaching it
to a Link's `Collision` property is a separate, later step done via the Data
tab (drag/assign the primitive onto the Link's `Collision` property),
unchanged by this rework.
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc
import FreeCADGui as fcgui

from ..utils.fc_utils import is_link, xlink_global_placement, xlink_object
from ._selection import document_robot, report_error

DocumentObject = Any


def resolve_anchor_point(action_label: str) -> fc.Vector | None:
    """Return the global anchor point for a Collision-primitive command's
    current selection: a single picked vertex (any object), or a single
    whole-object non-Link selection (an "LCS-style" object, matched the
    same loose way non-Link objects are elsewhere). Reports an error and
    returns None for anything else (nothing selected, >1 selected, a Link
    picked whole, an ambiguous/non-vertex sub-element, etc.).
    """
    error = f'Collision {action_label}: select exactly one vertex or coordinate-system object.'
    # resolve=0: keep the full selection path from the top-level object
    # (e.g. `Assembly` + 'trailer_body001.LCS.') instead of resolving it to
    # the leaf object. The resolved leaf of an LCS defined inside a part
    # lives in that part's own document, so its placement there ignores the
    # App::Link instance that positions the part in the Assembly - the
    # primitive then lands somewhere unrelated.
    selection = fcgui.Selection.getSelectionEx('', 0)
    if len(selection) != 1:
        report_error(error)
        return None
    entry = selection[0]
    sub_names = entry.SubElementNames
    if len(sub_names) == 1 and sub_names[0].rpartition('.')[2].startswith('Vertex'):
        return entry.PickedPoints[0]  # already global, 3D-view coordinates
    if len(sub_names) == 0:
        value = entry.Object
    elif len(sub_names) == 1 and sub_names[0].endswith('.'):
        value = (entry.Object, sub_names[0])  # whole sub-object picked via a path
    else:
        report_error(error)
        return None
    if is_link(xlink_object(value)):
        report_error(error)
        return None
    return xlink_global_placement(value).Base


class CollisionPrimitiveCommandBase:
    """Resolve an anchor point from the current selection, then open this
    primitive's Task Panel to size and preview it before committing.
    """

    action_label: str = ''  # set by subclasses, e.g. 'box'

    def make_task_panel(self, doc: DocumentObject, anchor: fc.Vector) -> Any:
        """Return this primitive's Task Panel instance. Overridden by subclasses."""
        raise NotImplementedError

    def IsActive(self) -> bool:
        return fc.ActiveDocument is not None

    def Activated(self) -> None:
        anchor = resolve_anchor_point(self.action_label)
        if anchor is None:
            return
        doc = fc.ActiveDocument
        robot = document_robot(doc)
        if robot is None:
            report_error(
                f'Collision {self.action_label}: the active document must contain exactly '
                'one Robot to add the collision primitive to.'
            )
            return
        doc.openTransaction(f'Collision {self.action_label}')
        panel = self.make_task_panel(doc, anchor)
        robot.addObject(panel.obj)
        fcgui.Control.showDialog(panel)
