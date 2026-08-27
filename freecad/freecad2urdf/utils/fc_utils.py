"""Small helpers for working with FreeCAD scripted objects (`App::FeaturePython`).

Kept dependency-light and FreeCAD-only (no GUI imports) so it can be used by
both object proxies (`objects/`) and commands (`commands/`).
"""

from __future__ import annotations

from abc import ABC
from typing import Any

import FreeCAD as fc

from .naming import urdf_safe_name  # noqa: F401  (re-exported for convenience)

# `App::FeaturePython`/`Gui::ViewProviderPython` objects are duck-typed by
# FreeCAD; there is no public base class to import for type hints, so `Any`
# is used at the type-hint level throughout this module.
DocumentObject = Any

# Group name used on our custom objects' Properties view, so they're easy to
# find among FreeCAD's own built-in property categories.
PROPERTY_CATEGORY = 'freecad2urdf'


def add_property(
        obj: DocumentObject,
        type_: str,
        name: str,
        help_: str,
        default: Any = None,
        category: str = PROPERTY_CATEGORY,
) -> str:
    """Add a dynamic property to `obj` if it doesn't already have one by that name.

    Returns the property's actual name (unchanged from `name`, since FreeCAD
    property names must already be valid Python identifiers). Safe to call
    every time `init_properties()` runs (e.g. on document restore), because
    it's a no-op when the property already exists.
    """
    if name not in obj.PropertiesList:
        obj.addProperty(type_, name, category, help_)
        if default is not None:
            setattr(obj, name, default)
    return name


class ProxyBase(ABC):
    """Common behavior shared by every `App::FeaturePython` proxy in this workbench.

    Subclasses set `Type` to a unique string identifying the FreeCAD object
    type (e.g. `'Freecad2Urdf::Link'`) and implement `init_properties()`.
    """

    Type: str = ''

    def __init__(self, obj: DocumentObject) -> None:
        obj.Proxy = self
        self.init_properties(obj)

    def init_properties(self, obj: DocumentObject) -> None:
        """Add this object's dynamic properties. Overridden by subclasses."""
        raise NotImplementedError

    def is_execute_ready(self, obj: DocumentObject) -> bool:
        """Return True if `obj` has finished restoring and has its `Proxy` set.

        Guards `execute()`/`onChanged()` against running on a half-restored
        object (e.g. while FreeCAD is loading a document), which is a common
        source of `AttributeError`s in scripted objects.
        """
        return bool(getattr(obj, 'Proxy', None) is self and obj.PropertiesList)

    def onDocumentRestored(self, obj: DocumentObject) -> None:
        """Re-add any properties introduced by a newer version of this workbench."""
        self.init_properties(obj)


def is_type(obj: DocumentObject, type_: str) -> bool:
    """Return True if `obj` is a scripted object of the given `Proxy.Type`."""
    return bool(getattr(getattr(obj, 'Proxy', None), 'Type', None) == type_)


def is_robot(obj: DocumentObject) -> bool:
    return is_type(obj, 'Freecad2Urdf::Robot')


def is_link(obj: DocumentObject) -> bool:
    return is_type(obj, 'Freecad2Urdf::Link')


def is_joint(obj: DocumentObject) -> bool:
    return is_type(obj, 'Freecad2Urdf::Joint')


def get_container(obj: DocumentObject) -> DocumentObject | None:
    """Return the object whose `Group` directly contains `obj` (its parent in
    the nested Robot/Link/Joint tree), or None if `obj` isn't in any Group.

    Walks `obj.InList` looking for a member whose `Group` property lists
    `obj` — the same pattern `Link.get_robot()` already used before this
    became a multi-level nested tree.
    """
    for parent in obj.InList:
        group = getattr(parent, 'Group', None)
        if group is not None and obj in group:
            return parent
    return None


def recompute_robot_objects(doc: DocumentObject, obj: DocumentObject) -> None:
    """Recompute only `obj`'s own Robot/Link/Joint tree, not the whole document.

    Every command in this workbench used to call plain `doc.recompute()`
    after a change, which recomputes *every* object in the document -
    including ones this workbench never touched, e.g. unrelated FreeCAD
    Assembly objects (a broken `DatumPoint`, say) that happen to sit in the
    same document. Those get force-recomputed and reprint their own stale
    errors to the Report View on every single Robot Link/Joint edit, which
    reads as this workbench having caused them. Scoping the recompute to
    just this robot's own object graph (`Robot` + all its `Link`s and
    `Joint`s) still recomputes everything a Robot/Link/Joint change could
    plausibly affect, without dragging in unrelated document objects that
    were never touched.

    `obj` may be a `Robot`, `Link`, or `Joint`. Falls back to recomputing
    just `obj` itself if a robot can't be resolved from it (not yet grouped
    under a Robot) or if walking its tree fails (e.g. a malformed/cyclic
    kinematic tree) - either way, still narrower than a full-document
    recompute.
    """
    robot = obj
    if is_link(obj):
        robot = obj.Proxy.get_robot(obj)
    elif is_joint(obj):
        parent_link = obj.Proxy.get_parent_link(obj)
        robot = parent_link.Proxy.get_robot(parent_link) if parent_link is not None else None

    if robot is None or not is_robot(robot):
        doc.recompute([obj])
        return

    try:
        scope = [robot, *robot.Proxy.get_links(robot), *robot.Proxy.get_joints(robot)]
    except ValueError:
        scope = [robot, obj]
    doc.recompute(scope)


def global_placement(obj: DocumentObject) -> fc.Placement:
    """Return `obj`'s placement in global/document coordinates.

    Uses `getGlobalPlacement()` when available (correct for an object nested
    inside a group/body with its own placement); falls back to the plain
    `Placement` property for objects that don't have it.
    """
    getter = getattr(obj, 'getGlobalPlacement', None)
    return getter() if getter is not None else obj.Placement


def active_document() -> DocumentObject:
    """Return the active document, raising a clear error if there isn't one."""
    doc = fc.ActiveDocument
    if doc is None:
        raise RuntimeError('No active FreeCAD document. Create or open one first.')
    return doc
