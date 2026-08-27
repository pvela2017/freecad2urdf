"""Additional urdf/validators.py coverage: multi-parent links."""

from freecad.freecad2urdf.urdf.model import UrdfJoint, UrdfLink, UrdfRobot
from freecad.freecad2urdf.urdf.validators import validate


def test_link_with_two_parent_joints_is_an_error():
    robot = UrdfRobot(
        name='r',
        links=[UrdfLink('a'), UrdfLink('b'), UrdfLink('c')],
        joints=[
            UrdfJoint('j1', type='fixed', parent='a', child='c'),
            UrdfJoint('j2', type='fixed', parent='b', child='c'),
        ],
    )
    errors = validate(robot)
    assert any('child of more than one joint' in e for e in errors)
