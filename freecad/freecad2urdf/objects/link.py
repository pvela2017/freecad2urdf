"""The `Link` scripted object: one rigid body of the robot.

A `Link` references existing FreeCAD geometry for its visual and collision
representations, has an origin frame (`Origin`/`Placement`), and (once
computed, see `inertia/calculator.py`) mass properties.

A `Link.Group` holds zero or more `Joint`s — this link's outgoing joints,
i.e. the joints connecting it to its child links. Created as
`App::DocumentObjectGroupPython` (FreeCAD's native scripted-group type)
rather than a plain `App::FeaturePython` with a manually added
`App::GroupExtensionPython`, mirroring `Robot`'s rationale (see
`objects/robot.py`): the native group type nests its `Group` children under
it in the tree view automatically; a `FeaturePython` with the extension
bolted on does not, without also extending the view provider.

`Visual`, `Collision`, `Origin` and `Placement` are grouped under the
"Elements" property category in the Data tab, mirroring how `PartDesign::Body`
groups its datum features under "Origin" — the category is purely a
property-editor grouping (a `group` string passed to `addProperty()`), not a
separate tree-view object. `MaterialCardPath`/`MaterialDensity` are likewise
grouped, under "Materials". Mass/inertia-related properties (`MassOverride`,
`SkipInertiaCalc`, `Mass`, `CenterOfMass`, and the
`Ixx`/`Iyy`/`Izz`/`Ixy`/`Ixz`/`Iyz` tensor components) are grouped under
"Inertial Parameters".

v1 placement model (see `docs/architecture.md` design decision #2): `Origin`
is an optional reference to a coordinate-system object used only as a
picking aid — assigning it *copies* its current global placement into
`Placement`, it is not kept continuously in sync. `Placement` is the link's
origin frame in global/document coordinates. For the root link (no incoming
joint), `Placement` is authoritative and user-set. For every other link, it
is overwritten by `resolve_placement()` as `parent_link.Placement *
incoming_joint.Origin` — i.e. forward kinematics — whenever the kinematic
tree is recomputed.
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc

from ..utils.fc_utils import (
    ProxyBase,
    add_property,
    get_container,
    is_joint,
    is_robot,
    xlink_global_placement,
)

DocumentObject = Any


class Link(ProxyBase):
    """Proxy (business logic) for the `Link` `App::FeaturePython` object."""

    Type = 'Freecad2Urdf::Link'

    def init_properties(self, obj: DocumentObject) -> None:
        # --- Geometry -------------------------------------------------
        # PropertyXLink, not PropertyLink: the whole point of this workbench
        # is to reference geometry from an assembly, where parts commonly
        # live in documents other than the one the Robot/Link objects are
        # created in. Plain PropertyLink rejects such "external" objects
        # outright ("PropertyLink does not support external object");
        # PropertyLinkGlobal turns out *not* to lift that restriction either
        # (verified) - PropertyXLink is FreeCAD's actual mechanism for
        # cross-document references (what App::Link itself uses). Its only
        # extra requirement is that both this document and the target's must
        # have been saved to disk at least once before a cross-document
        # assignment - same-document assignment works unsaved, same as
        # PropertyLink.
        add_property(
            obj, 'App::PropertyXLink', 'Visual',
            'FreeCAD object used as this link\'s URDF <visual> geometry, '
            'and as the source shape for inertia calculation.',
            category='Elements',
        )
        add_property(
            obj, 'App::PropertyXLink', 'Collision',
            'FreeCAD object used as this link\'s URDF <collision> geometry. '
            'May be the same as Visual until a simplified one is generated.',
            category='Elements',
        )

        # --- Origin frame ------------------------------------------------
        add_property(
            obj, 'App::PropertyXLink', 'Origin',
            'Optional coordinate-system object used as a picking aid to set '
            'Placement (assign it via the Data tab, which copies its '
            'placement into Placement). Not kept live in sync: moving it '
            'does not move Placement until reassigned.',
            category='Elements',
        )
        add_property(
            obj, 'App::PropertyPlacement', 'Placement',
            'This link\'s origin frame, in global/document coordinates. '
            'User-set directly (or via Origin, in the Data tab) for the '
            'root link; recomputed from the parent joint chain for every '
            'other link.',
            default=fc.Placement(),
            category='Elements',
        )
        # New property: existing saved documents self-heal it on load, since
        # onDocumentRestored already calls init_properties(obj) again - no
        # migration code needed.
        add_property(
            obj, 'App::PropertyString', 'LinkName',
            'Name used for this link\'s exported .dae mesh, replacing the '
            'old Label2-based naming. Free-form, like Label2 was: unlike '
            'Label, it does not need to be unique in the tree.',
            default='',
            category='Elements',
        )

        # --- Material / mass ----------------------------------------------
        add_property(
            obj, 'App::PropertyPath', 'MaterialCardPath',
            'FreeCAD material card (.FCMat) assigned to this link, used to '
            'look up density for inertia calculation. Falls back to the '
            'owning Robot\'s DefaultMaterialCardPath if empty.',
            category='Materials',
        )
        add_property(
            obj, 'App::PropertyString', 'MaterialDensity',
            'Density read from MaterialCardPath at the last inertia '
            'calculation (e.g. "1060 kg/m^3"), cached here for display.',
            category='Materials',
        )
        add_property(
            obj, 'App::PropertyBool', 'MassOverride',
            'If True, Mass below is user-entered instead of computed from '
            'density x volume; inertia is then back-computed from the '
            'shape\'s unit-density tensor scaled to that mass.',
            default=False,
            category='Inertial Parameters',
        )
        add_property(
            obj, 'App::PropertyBool', 'SkipInertiaCalc',
            'If True, "Calculate inertia" leaves this link\'s Mass/inertia '
            'untouched (for manual entry).',
            default=False,
            category='Inertial Parameters',
        )

        # --- Mass properties (written by inertia/calculator.py) -----------
        add_property(
            obj, 'App::PropertyMass', 'Mass', 'This link\'s mass.',
            default=fc.Units.Quantity('0 kg'),
            category='Inertial Parameters',
        )
        add_property(
            obj, 'App::PropertyPlacement', 'CenterOfMass',
            'Center of mass position and principal axes, relative to Origin.',
            default=fc.Placement(),
            category='Inertial Parameters',
        )
        for component in ('Ixx', 'Iyy', 'Izz', 'Ixy', 'Ixz', 'Iyz'):
            add_property(
                obj, 'App::PropertyFloat', component,
                f'Inertia tensor component {component}, in kg*m^2, about '
                f'CenterOfMass.',
                default=0.0,
                category='Inertial Parameters',
            )

    def get_robot(self, obj: DocumentObject) -> DocumentObject | None:
        """Return the `Robot` this link belongs to, or None if not (yet) grouped.

        Walks `get_container()` repeatedly until an `is_robot()` object is
        found or None is reached. This works because the containment chain
        strictly alternates Robot -> Link -> Joint -> Link -> Joint -> ...,
        so repeatedly asking "what contains this" from any Link or Joint
        eventually reaches the Robot.
        """
        container = get_container(obj)
        while container is not None and not is_robot(container):
            container = get_container(container)
        return container

    def get_incoming_joint(self, obj: DocumentObject) -> DocumentObject | None:
        """Return the joint this link is nested in, or None if this is the root."""
        container = get_container(obj)
        return container if container is not None and is_joint(container) else None

    def onChanged(self, obj: DocumentObject, prop: str) -> None:
        if prop == 'Group' and self.is_execute_ready(obj):
            self._validate_group(obj)
        if prop == 'Origin' and self.is_execute_ready(obj):
            self._sync_placement_from_origin(obj)

    def _validate_group(self, obj: DocumentObject) -> None:
        for child in obj.Group:
            if not is_joint(child):
                fc.Console.PrintError(
                    f'Link "{obj.Label}": Group must contain only Joints, got '
                    f'"{child.Label}" ({child.TypeId}).\n',
                )

    def _sync_placement_from_origin(self, obj: DocumentObject) -> None:
        """Copy `Origin`'s global placement into `Placement` (one-shot picking aid).

        Clearing `Origin` (setting it to None) intentionally does nothing
        here - it must not reset/erase `Placement`.
        """
        placement = xlink_global_placement(obj.Origin)
        if placement is None:
            return
        obj.Placement = placement


class ViewProviderLink:
    """View provider (display behavior) for the `Link` object."""

    def __init__(self, vobj: DocumentObject) -> None:
        vobj.Proxy = self

    def getIcon(self) -> str:
        from ..resources import icon_path
        return icon_path('link.svg')

    def attach(self, vobj: DocumentObject) -> None:
        self.ViewObject = vobj
        self.Object = vobj.Object

    def __getstate__(self) -> None:
        return None

    def __setstate__(self, state: None) -> None:
        return None


def make_link(doc: DocumentObject, name: str = 'Link') -> DocumentObject:
    """Create and return a new `Link` object in `doc` (not yet added to a Robot)."""
    obj = doc.addObject('App::DocumentObjectGroupPython', name)
    Link(obj)
    if fc.GuiUp:
        ViewProviderLink(obj.ViewObject)
    return obj
