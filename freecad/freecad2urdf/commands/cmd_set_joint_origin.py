"""Command: set a Joint's Origin from a native Assembly-workbench joint.

The user selects exactly one of this workbench's own `Joint` objects and
exactly one native FreeCAD Assembly-workbench joint object, in either order.
The Assembly joint's child-side global JCS placement (`Placement2` resolved
via `Reference2`) is written into the selected `Joint`'s `Origin` property,
expressed relative to that Joint's parent Link's `Placement` — i.e. this is
a one-time copy driven by the Assembly workbench's own solved joint
placement, not a live link: re-solving the assembly afterwards does not move
`Origin` until this command is run again.
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc
import FreeCADGui as fcgui

from ..resources import icon_path
from ..utils.fc_utils import recompute_robot_objects, xlink_object
from ..utils.placement_utils import resolve_link_placements
from ._selection import report_error, selected_joints, selected_objects

DocumentObject = Any


def _import_utils_assembly() -> Any | None:
    """Import and return FreeCAD's Assembly workbench `UtilsAssembly` module, or None.

    Only importable once the Assembly module has been initialized in this
    FreeCAD session, so this is done lazily rather than at module import time.
    """
    try:
        import UtilsAssembly
    except ImportError:
        return None
    return UtilsAssembly


def is_assembly_joint(obj: DocumentObject) -> bool:
    """Return True if `obj` is a native FreeCAD Assembly-workbench joint.

    There is no dedicated TypeId for these; FreeCAD's own Assembly workbench
    detects one internally the same way (`UtilsAssembly.py`): a plain
    `App::FeaturePython` with a `JointType` property. Our own `Joint` object
    also has a `JointType` property, so the extra `Reference1`/`Reference2`/
    `Placement1`/`Placement2` checks (which our own `Joint` does NOT have)
    and the `TypeId` check (our own `Joint` is `App::DocumentObjectGroupPython`,
    never `App::FeaturePython`) are load-bearing for telling the two apart.
    """
    return (
        obj.TypeId == 'App::FeaturePython'
        and hasattr(obj, 'JointType')
        and hasattr(obj, 'Reference1')
        and hasattr(obj, 'Reference2')
        and hasattr(obj, 'Placement1')
        and hasattr(obj, 'Placement2')
    )


def set_joint_origin(robot_joint: DocumentObject, assembly_joint: DocumentObject) -> None:
    """Write `robot_joint.Origin` from `assembly_joint`'s solved child-side JCS placement.

    Pure orchestration, independent of GUI selection state: does not open or
    commit a document transaction itself (the caller owns that). Raises
    `ValueError` before making any changes for this joint's own precondition
    failures (missing parent/child Link, incomplete assembly-joint
    references, missing `UtilsAssembly`). `resolve_link_placements(robot)` is
    called after `Origin` has already been written, and it can itself raise
    `ValueError` separately if the robot's broader kinematic tree is
    malformed (unrelated to this joint) — callers should still treat any
    `ValueError` from this function as "wrap in a transaction and roll back,"
    which is exactly what `Activated()` below already does.

    Also syncs `robot_joint.Label`, `robot_joint.Label2`, and
    `robot_joint.JointName` from `assembly_joint.Label` every time this
    command is run, overwriting any prior value. `Label2` and `JointName`
    are plain string properties with no uniqueness enforcement, so they
    reliably end up holding the exact value of `assembly_joint.Label` — this
    is what URDF export actually consumes. `Label` is set best-effort only:
    FreeCAD enforces document-wide `Label` uniqueness, and `assembly_joint`
    itself is normally still present in the same document under that exact
    Label at the moment of the copy, so FreeCAD will auto-suffix
    `robot_joint.Label` (e.g. `"Foo"` -> `"Foo001"`) rather than raise —
    callers should not assume `robot_joint.Label == assembly_joint.Label`
    afterwards.
    """
    parent_link = robot_joint.Proxy.get_parent_link(robot_joint)
    child_link = robot_joint.Proxy.get_child(robot_joint)
    if parent_link is None:
        raise ValueError(f'Joint "{robot_joint.Label}" has no parent Link.')
    if child_link is None:
        raise ValueError(f'Joint "{robot_joint.Label}" has no child Link.')

    if (
        getattr(assembly_joint, 'Reference1', None) is None
        or getattr(assembly_joint, 'Reference2', None) is None
        or getattr(assembly_joint, 'Placement1', None) is None
        or getattr(assembly_joint, 'Placement2', None) is None
    ):
        raise ValueError(
            f'Assembly joint "{assembly_joint.Label}" is missing Reference1/Reference2/'
            f'Placement1/Placement2 (e.g. a one-sided "GroundedJoint") — cannot resolve it.',
        )

    utils_assembly = _import_utils_assembly()
    if utils_assembly is None:
        raise ValueError(
            'Could not import UtilsAssembly. Is the Assembly workbench initialized '
            'in this FreeCAD session?',
        )

    global_jcs2 = utils_assembly.getJcsGlobalPlc(
        assembly_joint.Placement2, assembly_joint.Reference2,
    )

    # Best-effort, non-blocking sanity check #1: does Reference2 plausibly
    # match the Robot Joint's child Link's Visual/Collision/Origin? Either
    # direction of containment counts as a match: `ref2_obj` may be a
    # container whose InListRecursive contains one of these candidates (e.g.
    # a Body containing the linked feature), or one of these candidates may
    # itself be a container whose InListRecursive contains `ref2_obj` (e.g.
    # `Visual`/`Collision` is set to a Body/Part and `Reference2` points at a
    # specific sub-feature nested inside it — the structure native
    # Assembly-workbench joints commonly reference, per `JointObject.py`'s
    # `setJointConnectors()`).
    ref2_obj = assembly_joint.Reference2[0]
    candidates = [
        candidate for candidate in (
            xlink_object(value)
            for value in (child_link.Visual, child_link.Collision, child_link.Origin)
        )
        if candidate is not None
    ]
    matched = any(
        ref2_obj == candidate
        or ref2_obj in candidate.InListRecursive
        or candidate in ref2_obj.InListRecursive
        for candidate in candidates
    )
    if not matched:
        fc.Console.PrintWarning(
            f'Set Joint Origin: the assembly joint\'s second reference '
            f'("{ref2_obj.Label}") doesn\'t appear to match child Link '
            f'"{child_link.Label}"\'s Visual/Collision/Origin — proceeding anyway.\n',
        )

    # Best-effort, non-blocking sanity check #2.
    if parent_link.Placement == fc.Placement():
        fc.Console.PrintWarning(
            f'Set Joint Origin: parent Link "{parent_link.Label}"\'s Placement is still '
            f'identity — did you forget to set its Origin (Data tab) first? Proceeding anyway.\n',
        )

    robot_joint.Origin = parent_link.Placement.inverse().multiply(global_jcs2)
    robot_joint.Label = assembly_joint.Label
    robot_joint.Label2 = assembly_joint.Label
    robot_joint.JointName = assembly_joint.Label

    robot = parent_link.Proxy.get_robot(parent_link)
    if robot is not None:
        resolve_link_placements(robot)


class SetJointOriginCommand:
    """Set the selected Joint's Origin from a selected native Assembly joint.

    Select exactly one Joint and exactly one native Assembly-workbench joint,
    in either order.
    """

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('set_joint.svg'),
            'MenuText': 'Set Joint Origin',
            'ToolTip': 'Set a Joint\'s Origin from a selected Assembly-workbench joint.',
        }

    def IsActive(self) -> bool:
        return fc.ActiveDocument is not None

    def Activated(self) -> None:
        selection = selected_objects()
        robot_joints = selected_joints()
        assembly_joints = [obj for obj in selection if is_assembly_joint(obj)]
        if len(selection) != 2 or len(robot_joints) != 1 or len(assembly_joints) != 1:
            report_error(
                'Set Joint Origin: select exactly one Robot Joint and exactly one '
                'Assembly joint.',
            )
            return
        robot_joint, assembly_joint = robot_joints[0], assembly_joints[0]
        doc = fc.ActiveDocument
        doc.openTransaction('Set Joint Origin')
        try:
            set_joint_origin(robot_joint, assembly_joint)
        except ValueError as exc:
            doc.abortTransaction()
            report_error(f'Set Joint Origin: {exc}')
            return
        doc.commitTransaction()
        recompute_robot_objects(doc, robot_joint)


fcgui.addCommand('Freecad2Urdf_SetJointOrigin', SetJointOriginCommand())
