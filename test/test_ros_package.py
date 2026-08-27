"""Plain-Python tests for urdf/ros_package.py — no FreeCAD installation required.

Run with: pytest
"""

from freecad.freecad2urdf.urdf.ros_package import is_valid_ros_package_name, mesh_uri


def test_mesh_uri_relative_path_style_returns_path_unchanged():
    assert mesh_uri('Relative path', '', 'meshes/arm.dae') == 'meshes/arm.dae'


def test_mesh_uri_relative_path_style_ignores_nonempty_package():
    # 'Relative path' must return the bare path even when a ros_package is
    # set - the style, not the package name, decides the output format.
    assert mesh_uri('Relative path', 'my_robot', 'meshes/arm.dae') == 'meshes/arm.dae'


def test_mesh_uri_package_style_returns_package_uri():
    assert (
        mesh_uri('package://', 'my_robot', 'meshes/arm.dae')
        == 'package://my_robot/meshes/arm.dae'
    )


def test_mesh_uri_file_find_style_returns_find_substitution_uri():
    assert (
        mesh_uri('file://$(find)', 'my_robot', 'meshes/arm.dae')
        == 'file://$(find my_robot)/meshes/arm.dae'
    )


def test_valid_name_simple_word():
    assert is_valid_ros_package_name('my_robot')


def test_valid_name_single_letter():
    assert is_valid_ros_package_name('a')


def test_valid_name_with_digits():
    assert is_valid_ros_package_name('a1_b2')


def test_invalid_empty_string():
    assert not is_valid_ros_package_name('')


def test_invalid_uppercase():
    assert not is_valid_ros_package_name('MyRobot')


def test_invalid_leading_digit():
    assert not is_valid_ros_package_name('1robot')


def test_invalid_hyphen():
    assert not is_valid_ros_package_name('my-robot')


def test_invalid_space():
    assert not is_valid_ros_package_name('my robot')


def test_valid_name_trailing_underscore():
    assert is_valid_ros_package_name('my_robot_')


def test_valid_name_digits_after_first_char():
    assert is_valid_ros_package_name('a123')


def test_invalid_leading_underscore():
    assert not is_valid_ros_package_name('_my_robot')


def test_mesh_uri_package_style_with_invalid_package_name_still_builds_uri():
    # Validation is advisory-only (a live UI warning) — mesh_uri() itself
    # must never block/reject/sanitize an invalid ros_package value.
    assert (
        mesh_uri('package://', 'My-Robot 1', 'meshes/arm.dae')
        == 'package://My-Robot 1/meshes/arm.dae'
    )


def test_mesh_uri_file_find_style_with_invalid_package_name_still_builds_uri():
    assert (
        mesh_uri('file://$(find)', 'My-Robot 1', 'meshes/arm.dae')
        == 'file://$(find My-Robot 1)/meshes/arm.dae'
    )
