"""Forward-kinematics helpers: composing link/joint placements along a chain."""

from __future__ import annotations

from typing import Any, Iterable

import FreeCAD as fc

DocumentObject = Any


def compose_placements(placements: Iterable[fc.Placement]) -> fc.Placement:
    """Compose a chain of placements root-to-tip into a single global placement.

    Equivalent to `placements[0] * placements[1] * ... * placements[-1]`.
    Returns the identity placement for an empty chain.
    """
    result = fc.Placement()
    for placement in placements:
        result = result.multiply(placement)
    return result


def resolve_link_placements(robot: DocumentObject) -> None:
    """Recompute `Placement` for every non-root link of `robot`, in topological order.

    The root link's `Placement` is left untouched (it is user-set, directly
    or via the Data tab's `Origin` property). Every other link's `Placement` is set to
    `parent_link.Placement * joint.Origin`. Raises `ValueError` if the
    robot's joints don't form a single valid tree (enforced via
    `Robot.get_links`).
    """
    robot.Proxy.get_links(robot)  # fail fast: raises ValueError on a malformed/cyclic tree
    root = robot.Proxy.get_root_link(robot)
    if root is None:
        return

    def visit(link: DocumentObject) -> None:
        for joint in link.Group:
            child = joint.Proxy.get_child(joint)
            if child is not None:
                child.Placement = link.Placement.multiply(joint.Origin)
                visit(child)

    visit(root)
