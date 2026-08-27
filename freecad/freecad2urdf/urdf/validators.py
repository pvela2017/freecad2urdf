"""Structural validation of a `UrdfRobot` before writing it out.

No `FreeCAD` import - unit-testable with plain `pytest`. Name sanitization
itself lives in `utils/naming.py`; this module checks the *assembled*
model's internal consistency (every joint's parent/child resolves to a real
link, exactly one root, no duplicate names) - problems that, unlike a bad
character in a name, can't be silently auto-corrected and must be reported
back to the caller instead.
"""

from __future__ import annotations

from .model import UrdfRobot


def validate(robot: UrdfRobot) -> list[str]:
    """Return a list of human-readable problems with `robot`. Empty means valid."""
    errors: list[str] = []

    if not robot.name:
        errors.append('Robot has no name.')

    link_names = [link.name for link in robot.links]
    if not link_names:
        errors.append('Robot has no links.')
    duplicate_links = {name for name in link_names if link_names.count(name) > 1}
    for name in sorted(duplicate_links):
        errors.append(f'Duplicate link name: "{name}".')

    joint_names = [joint.name for joint in robot.joints]
    duplicate_joints = {name for name in joint_names if joint_names.count(name) > 1}
    for name in sorted(duplicate_joints):
        errors.append(f'Duplicate joint name: "{name}".')

    link_name_set = set(link_names)
    children: list[str] = []
    for joint in robot.joints:
        if joint.parent not in link_name_set:
            errors.append(f'Joint "{joint.name}": parent link "{joint.parent}" does not exist.')
        if joint.child not in link_name_set:
            errors.append(f'Joint "{joint.name}": child link "{joint.child}" does not exist.')
        if joint.parent == joint.child:
            errors.append(
                f'Joint "{joint.name}": parent and child are the same link '
                f'("{joint.parent}").',
            )
        children.append(joint.child)

    duplicate_children = {name for name in children if children.count(name) > 1}
    for name in sorted(duplicate_children):
        errors.append(f'Link "{name}" is the child of more than one joint.')

    if link_names and not duplicate_links:
        roots = [name for name in link_names if name not in children]
        if len(roots) != 1:
            errors.append(
                f'Expected exactly one root link (a link that is no '
                f'joint\'s child), found {len(roots)}: {roots or "none"}.',
            )

    joint_name_set = set(joint_names)
    mimic_targets: dict[str, str] = {}
    for joint in robot.joints:
        if joint.mimic_joint is None:
            continue
        if joint.mimic_joint == joint.name:
            errors.append(f'Joint "{joint.name}": cannot mimic itself.')
        elif joint.mimic_joint not in joint_name_set:
            errors.append(
                f'Joint "{joint.name}": mimics unknown joint "{joint.mimic_joint}".',
            )
        else:
            mimic_targets[joint.name] = joint.mimic_joint

    visited: set[str] = set()
    for start in mimic_targets:
        if start in visited:
            continue
        chain = [start]
        seen_in_chain = {start}
        current = start
        while current in mimic_targets:
            current = mimic_targets[current]
            if current in visited:
                # Already classified by a previous walk (either as part of a
                # reported cycle or a confirmed non-cyclic chain) - this walk
                # just feeds into it, so stop here without re-reporting.
                visited.update(chain)
                break
            if current in seen_in_chain:
                cycle_start = chain.index(current)
                cycle_names = chain[cycle_start:]
                visited.update(cycle_names)
                errors.append(
                    f'Mimic cycle detected: {" -> ".join(cycle_names)} -> {cycle_names[0]}.',
                )
                break
            chain.append(current)
            seen_in_chain.add(current)
        else:
            visited.update(chain)

    return errors
