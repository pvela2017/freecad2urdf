"""Selection-reading helpers shared by the command classes in this package.

Private to this package (leading underscore): commands share it directly by
relative import, it isn't part of the workbench's public API.
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc
import FreeCADGui as fcgui

from ..utils.fc_utils import is_joint, is_link, is_robot

DocumentObject = Any


def selected_objects() -> list[DocumentObject]:
    """Return the currently selected document objects, in selection order."""
    return fcgui.Selection.getSelection()


def selected_links() -> list[DocumentObject]:
    """Return the selected objects that are `Link`s, in selection order."""
    return [obj for obj in selected_objects() if is_link(obj)]


def selected_joints() -> list[DocumentObject]:
    """Return the selected objects that are this workbench's own `Joint`s, in selection order."""
    return [obj for obj in selected_objects() if is_joint(obj)]


def selected_robot() -> DocumentObject | None:
    """Return the selected `Robot`, if exactly one is selected."""
    robots = [obj for obj in selected_objects() if is_robot(obj)]
    return robots[0] if len(robots) == 1 else None


def document_robot(doc: DocumentObject) -> DocumentObject | None:
    """Return the sole `Robot` present anywhere in `doc.Objects`, if there is
    exactly one. Unlike `selected_robot()`, this scans the whole document,
    not the current selection.
    """
    robots = [obj for obj in doc.Objects if is_robot(obj)]
    return robots[0] if len(robots) == 1 else None


def report_error(message: str) -> None:
    """Print `message` to FreeCAD's Report View as an error."""
    fc.Console.PrintError(f'{message}\n')
