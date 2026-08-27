"""Plain-Python tests for urdf/validators.py — no FreeCAD installation required."""

from freecad.freecad2urdf.urdf.model import UrdfJoint, UrdfLink, UrdfRobot
from freecad.freecad2urdf.urdf.validators import validate


def _robot(links, joints=()):
    return UrdfRobot(name='r', links=list(links), joints=list(joints))


def test_valid_two_link_robot_has_no_errors():
    robot = _robot(
        [UrdfLink('base'), UrdfLink('arm')],
        [UrdfJoint('j1', type='fixed', parent='base', child='arm')],
    )
    assert validate(robot) == []


def test_missing_name_is_an_error():
    robot = UrdfRobot(name='', links=[UrdfLink('base')])
    errors = validate(robot)
    assert any('no name' in e for e in errors)


def test_no_links_is_an_error():
    errors = validate(_robot([]))
    assert any('no links' in e for e in errors)


def test_duplicate_link_name_is_an_error():
    robot = _robot([UrdfLink('base'), UrdfLink('base')])
    errors = validate(robot)
    assert any('Duplicate link name' in e for e in errors)


def test_duplicate_joint_name_is_an_error():
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b'), UrdfLink('c')],
        [
            UrdfJoint('j', type='fixed', parent='a', child='b'),
            UrdfJoint('j', type='fixed', parent='b', child='c'),
        ],
    )
    errors = validate(robot)
    assert any('Duplicate joint name' in e for e in errors)


def test_joint_referencing_missing_parent_is_an_error():
    robot = _robot(
        [UrdfLink('base')],
        [UrdfJoint('j1', type='fixed', parent='nonexistent', child='base')],
    )
    errors = validate(robot)
    assert any('parent link "nonexistent" does not exist' in e for e in errors)


def test_joint_referencing_missing_child_is_an_error():
    robot = _robot(
        [UrdfLink('base')],
        [UrdfJoint('j1', type='fixed', parent='base', child='nonexistent')],
    )
    errors = validate(robot)
    assert any('child link "nonexistent" does not exist' in e for e in errors)


def test_joint_with_same_parent_and_child_is_an_error():
    robot = _robot([UrdfLink('base')], [UrdfJoint('j1', type='fixed', parent='base', child='base')])
    errors = validate(robot)
    assert any('parent and child are the same link' in e for e in errors)


def test_single_link_no_joints_has_no_errors():
    # A one-link robot (no joints at all) is a valid, trivial tree.
    assert validate(_robot([UrdfLink('base')])) == []


def test_two_disconnected_roots_is_an_error():
    robot = _robot([UrdfLink('a'), UrdfLink('b')])  # no joint connecting them
    errors = validate(robot)
    assert any('exactly one root link' in e for e in errors)


def test_cycle_is_an_error():
    robot = _robot(
        [UrdfLink('a'), UrdfLink('b')],
        [
            UrdfJoint('j1', type='fixed', parent='a', child='b'),
            UrdfJoint('j2', type='fixed', parent='b', child='a'),
        ],
    )
    errors = validate(robot)
    assert any('exactly one root link' in e for e in errors)
