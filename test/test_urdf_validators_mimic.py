"""Additional urdf/validators.py coverage: <mimic> structural checks."""

import itertools

from freecad.freecad2urdf.urdf.model import UrdfJoint, UrdfLink, UrdfRobot
from freecad.freecad2urdf.urdf.validators import validate


def _robot(links, joints=()):
    return UrdfRobot(name='r', links=list(links), joints=list(joints))


def test_self_mimic_is_an_error():
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b')],
        [
            UrdfJoint('j1', type='revolute', parent='a', child='b', mimic_joint='j1'),
        ],
    )
    errors = validate(robot)
    assert any('cannot mimic itself' in e for e in errors)


def test_unknown_mimic_target_is_an_error():
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b')],
        [
            UrdfJoint('j1', type='revolute', parent='a', child='b', mimic_joint='nonexistent'),
        ],
    )
    errors = validate(robot)
    assert any('mimics unknown joint "nonexistent"' in e for e in errors)


def test_two_joint_mimic_cycle_is_an_error():
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b'), UrdfLink('c')],
        [
            UrdfJoint('j1', type='revolute', parent='a', child='b', mimic_joint='j2'),
            UrdfJoint('j2', type='revolute', parent='b', child='c', mimic_joint='j1'),
        ],
    )
    errors = validate(robot)
    assert any('Mimic cycle detected' in e for e in errors)


def test_three_joint_mimic_cycle_is_an_error():
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b'), UrdfLink('c'), UrdfLink('d')],
        [
            UrdfJoint('j1', type='revolute', parent='a', child='b', mimic_joint='j2'),
            UrdfJoint('j2', type='revolute', parent='b', child='c', mimic_joint='j3'),
            UrdfJoint('j3', type='revolute', parent='c', child='d', mimic_joint='j1'),
        ],
    )
    errors = validate(robot)
    assert any('Mimic cycle detected' in e for e in errors)


def test_tail_joint_into_existing_cycle_reports_cycle_once():
    # a_tail mimics into the j1/j2 cycle without being part of it; the cycle
    # must be reported exactly once, not once per joint that feeds into it.
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b'), UrdfLink('c'), UrdfLink('d')],
        [
            UrdfJoint('j1', type='revolute', parent='b', child='c', mimic_joint='j2'),
            UrdfJoint('j2', type='revolute', parent='c', child='d', mimic_joint='j1'),
            UrdfJoint('a_tail', type='revolute', parent='a', child='b', mimic_joint='j1'),
        ],
    )
    errors = validate(robot)
    assert sum('Mimic cycle detected' in e for e in errors) == 1


def test_tail_joint_into_existing_cycle_reports_cycle_once_regardless_of_order():
    joints_by_name = {
        'j1': UrdfJoint('j1', type='revolute', parent='b', child='c', mimic_joint='j2'),
        'j2': UrdfJoint('j2', type='revolute', parent='c', child='d', mimic_joint='j1'),
        'a_tail': UrdfJoint('a_tail', type='revolute', parent='a', child='b', mimic_joint='j1'),
    }
    for perm in itertools.permutations(joints_by_name):
        robot = _robot(
            [UrdfLink('a'), UrdfLink('b'), UrdfLink('c'), UrdfLink('d')],
            [joints_by_name[name] for name in perm],
        )
        errors = validate(robot)
        count = sum('Mimic cycle detected' in e for e in errors)
        assert count == 1, f'expected exactly 1 cycle error for order {perm}, got {count}: {errors}'


def test_valid_mimic_chain_has_no_mimic_errors():
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b'), UrdfLink('c')],
        [
            UrdfJoint('j1', type='revolute', parent='a', child='b', mimic_joint='j2'),
            UrdfJoint('j2', type='revolute', parent='b', child='c'),
        ],
    )
    assert validate(robot) == []
