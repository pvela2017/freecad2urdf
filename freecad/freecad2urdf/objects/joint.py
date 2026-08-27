"""The `Joint` scripted object: connects a parent `Link` to a child `Link`.

There is no stored `Parent`/`Child` property. The parent link is implicit:
whichever `Link`'s `Group` contains this Joint (`get_parent_link()`, via
`InList`/`get_container`). The child link is a computed accessor, not a
stored/editable property: the sole `Link` nested inside this Joint's own
`Group` (`get_child()`). `Type` uses exactly URDF's joint-type vocabulary so
export is a direct mapping.

`MimicJoint`/`Multiplier`/`Offset` are unaffected by this nested-containment
change: `MimicJoint` is still a plain `App::PropertyLink` pointing directly
at another `Joint` object in the same document.

`JointType`/`Origin`/`Axis` are grouped under the "Elements" property
category, `LowerLimit`/`UpperLimit`/`Effort`/`Velocity` under "Limits", and
`MimicJoint`/`Multiplier`/`Offset` under "Mimic" (a `group` string passed to
`addProperty()`, purely a property-editor grouping), mirroring RobotCAD's
Joint panel layout. RobotCAD also has an "Internal" (computed/cached
placements) category; that doesn't apply here — we don't cache a resolved
joint placement (see `docs/architecture.md` design decision #9).
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc

from ..utils.fc_utils import ProxyBase, add_property, get_container, is_link

DocumentObject = Any

# Matches URDF's <joint type="..."> exactly.
JOINT_TYPES = ['fixed', 'revolute', 'prismatic', 'continuous', 'planar', 'floating']

# Joint types for which Axis/LowerLimit/UpperLimit/Effort/Velocity are meaningful.
_TYPES_WITH_AXIS = {'revolute', 'prismatic', 'continuous', 'planar'}
_TYPES_WITH_LIMITS = {'revolute', 'prismatic'}
# Joint types for which MimicJoint/Multiplier/Offset are meaningful.
_TYPES_WITH_MIMIC = {'revolute', 'prismatic', 'continuous'}


class Joint(ProxyBase):
    """Proxy (business logic) for the `Joint` `App::FeaturePython` object."""

    Type = 'Freecad2Urdf::Joint'

    def init_properties(self, obj: DocumentObject) -> None:
        add_property(
            obj, 'App::PropertyString', 'JointName',
            'The name written as `<joint name="...">` in the exported URDF. '
            'Defaults to the object Label if left empty.',
            category='Elements',
        )
        add_property(
            obj, 'App::PropertyEnumeration', 'JointType',
            'URDF joint type.', default=JOINT_TYPES,
            category='Elements',
        )
        add_property(
            obj, 'App::PropertyPlacement', 'Origin',
            'Child link\'s frame, expressed relative to the parent link\'s '
            'Lcs/Placement. Written as this joint\'s URDF <origin>.',
            default=fc.Placement(),
            category='Elements',
        )
        add_property(
            obj, 'App::PropertyVector', 'Axis',
            'Joint axis of rotation/translation, in the child link\'s frame. '
            'Ignored for "fixed" and "floating" joints.',
            default=fc.Vector(0, 0, 1),
            category='Elements',
        )
        add_property(
            obj, 'App::PropertyFloat', 'LowerLimit',
            'Lower joint limit (rad for revolute, m for prismatic). '
            'Ignored except for "revolute"/"prismatic".',
            category='Limits',
        )
        add_property(
            obj, 'App::PropertyFloat', 'UpperLimit',
            'Upper joint limit (rad for revolute, m for prismatic). '
            'Ignored except for "revolute"/"prismatic".',
            category='Limits',
        )
        add_property(
            obj, 'App::PropertyFloat', 'Effort',
            'Maximum joint effort (N*m or N), written as URDF <limit effort="...">.',
            category='Limits',
        )
        add_property(
            obj, 'App::PropertyFloat', 'Velocity',
            'Maximum joint velocity (rad/s or m/s), written as URDF <limit velocity="...">.',
            category='Limits',
        )
        # Plain PropertyLink (not PropertyXLink): MimicJoint always points to
        # another Joint created in this same document, never to external
        # assembly geometry.
        add_property(
            obj, 'App::PropertyLink', 'MimicJoint',
            'The Joint this joint mimics. When set, this joint\'s position is '
            'computed from MimicJoint\'s position as Multiplier * position + '
            'Offset (URDF\'s <mimic>). There is no separate enable/disable '
            'flag: a None MimicJoint means "no mimic".',
            category='Mimic',
        )
        add_property(
            obj, 'App::PropertyFloat', 'Multiplier',
            'Multiplier applied to MimicJoint\'s position, written as URDF '
            '<mimic multiplier="...">.',
            default=1.0,
            category='Mimic',
        )
        # Unlike LowerLimit/UpperLimit above, which are already stored in
        # URDF-native units (rad/m), this Offset is DELIBERATELY stored in
        # FreeCAD-native units (degrees for revolute/continuous, millimeters
        # for prismatic). Do not "fix" this to match LowerLimit/UpperLimit.
        add_property(
            obj, 'App::PropertyFloat', 'Offset',
            'Offset added to Multiplier * MimicJoint\'s position, written as '
            'URDF <mimic offset="...">. Stored in FreeCAD-native units (deg '
            'for revolute/continuous, mm for prismatic), NOT URDF-native '
            'units (rad/m) — unlike LowerLimit/UpperLimit above.',
            default=0.0,
            category='Mimic',
        )

    def onChanged(self, obj: DocumentObject, prop: str) -> None:
        if prop == 'Group' and self.is_execute_ready(obj):
            self._validate_group(obj)
        if prop == 'MimicJoint' and self.is_execute_ready(obj):
            self._validate_mimic_joint(obj)

    def _validate_group(self, obj: DocumentObject) -> None:
        if len(obj.Group) != 1 or not is_link(obj.Group[0]):
            fc.Console.PrintError(
                f'Joint "{obj.Label}": Group must contain exactly one Link '
                f'(its child).\n',
            )

    def get_parent_link(self, obj: DocumentObject) -> DocumentObject | None:
        """Return the Link whose `Group` contains this joint, or None."""
        container = get_container(obj)
        return container if container is not None and is_link(container) else None

    def get_child(self, obj: DocumentObject) -> DocumentObject | None:
        """Return the sole Link nested in this joint's own `Group`, or None.

        Raises `ValueError` if `obj.Group` contains more than one Link — the
        shape rule (`onChanged` above) normally prevents this, but callers
        should fail loudly rather than silently pick one, consistent with
        `Robot.get_root_link()`.
        """
        if len(obj.Group) > 1:
            raise ValueError(
                f'Joint "{obj.Label}" has {len(obj.Group)} objects in its '
                f'Group, expected at most one (its child Link).',
            )
        return obj.Group[0] if obj.Group else None

    def _validate_mimic_joint(self, obj: DocumentObject) -> None:
        if obj.MimicJoint is None:
            return
        types = {obj.JointType, obj.MimicJoint.JointType}
        # A continuous joint mimicking a revolute one (or vice versa) is
        # kinematically compatible, so that combination is allowed.
        if obj.MimicJoint.JointType != obj.JointType and types != {'continuous', 'revolute'}:
            fc.Console.PrintError(
                f'Joint "{obj.Label}": MimicJoint "{obj.MimicJoint.Label}" has a '
                f'different JointType ("{obj.MimicJoint.JointType}") than this '
                f'joint ("{obj.JointType}").\n',
            )

    def is_fixed(self, obj: DocumentObject) -> bool:
        return obj.JointType == 'fixed'

    def has_axis(self, obj: DocumentObject) -> bool:
        return obj.JointType in _TYPES_WITH_AXIS

    def has_limits(self, obj: DocumentObject) -> bool:
        return obj.JointType in _TYPES_WITH_LIMITS

    def has_mimic(self, obj: DocumentObject) -> bool:
        return obj.JointType in _TYPES_WITH_MIMIC


class ViewProviderJoint:
    """View provider (display behavior) for the `Joint` object."""

    def __init__(self, vobj: DocumentObject) -> None:
        vobj.Proxy = self

    def getIcon(self) -> str:
        from ..resources import icon_path
        return icon_path('joint.svg')

    def attach(self, vobj: DocumentObject) -> None:
        self.ViewObject = vobj
        self.Object = vobj.Object

    def __getstate__(self) -> None:
        return None

    def __setstate__(self, state: None) -> None:
        return None


def make_joint(
        doc: DocumentObject,
        parent: DocumentObject,
        joint_type: str = 'fixed',
        name: str = 'Joint',
        child_name: str = 'Link',
) -> DocumentObject:
    """Create a new `Joint` nested in `parent`'s `Group`, with a brand-new
    child `Link` nested in the new Joint's own `Group` — one atomic unit,
    a Joint is never observably childless. Returns the Joint object; use
    `joint.Proxy.get_child(joint)` to get the new child Link.
    """
    from .link import make_link

    if joint_type not in JOINT_TYPES:
        raise ValueError(f'Unknown joint type "{joint_type}", expected one of {JOINT_TYPES}.')
    obj = doc.addObject('App::DocumentObjectGroupPython', name)
    Joint(obj)
    obj.JointType = joint_type
    parent.addObject(obj)
    child = make_link(doc, child_name)
    obj.addObject(child)
    if fc.GuiUp:
        ViewProviderJoint(obj.ViewObject)
    return obj
