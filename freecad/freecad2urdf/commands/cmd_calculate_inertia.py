"""Command: calculate mass and inertia for the selected Link, or for every Link of a Robot."""

from __future__ import annotations

import FreeCAD as fc
import FreeCADGui as fcgui

from ..inertia.calculator import compute_link_inertia_and_sync_robot, compute_robot_inertia
from ..resources import icon_path
from ..utils.fc_utils import is_link, is_robot, recompute_robot_objects
from ._selection import report_error, selected_objects


class CalculateInertiaCommand:
    """Compute Mass/CenterOfMass/inertia for the selected Link, or for every Link of a selected
    Robot (aggregating Robot.Mass either way)."""

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('inertia.svg'),
            'MenuText': 'Calculate Inertia',
            'ToolTip': (
                'Calculate mass and inertia: for the selected Link only, or for every '
                'Link if a Robot is selected.'
            ),
        }

    def IsActive(self) -> bool:
        selection = selected_objects()
        return fc.ActiveDocument is not None and len(selection) == 1 and (
            is_link(selection[0]) or is_robot(selection[0])
        )

    def Activated(self) -> None:
        selection = selected_objects()
        if len(selection) != 1 or not (is_link(selection[0]) or is_robot(selection[0])):
            report_error('Calculate Inertia: select exactly one Link or Robot.')
            return
        obj = selection[0]

        doc = fc.ActiveDocument
        doc.openTransaction('Calculate Inertia')
        if is_robot(obj):
            errors = compute_robot_inertia(obj)
        else:
            errors = compute_link_inertia_and_sync_robot(obj)
        doc.commitTransaction()
        recompute_robot_objects(doc, obj)

        for error in errors:
            report_error(f'Calculate Inertia: {error}')
        if not errors:
            if is_robot(obj):
                fc.Console.PrintMessage(
                    f'Calculate Inertia: done, Robot "{obj.Label}" mass = {obj.Mass}.\n',
                )
            else:
                robot = obj.Proxy.get_robot(obj)
                if robot is not None:
                    fc.Console.PrintMessage(
                        f'Calculate Inertia: done, Link "{obj.Label}" mass = {obj.Mass}; '
                        f'Robot "{robot.Label}" mass = {robot.Mass}.\n',
                    )
                else:
                    fc.Console.PrintMessage(
                        f'Calculate Inertia: done, Link "{obj.Label}" mass = {obj.Mass} '
                        f'(not in a Robot, no resync).\n',
                    )


fcgui.addCommand('Freecad2Urdf_CalculateInertia', CalculateInertiaCommand())
