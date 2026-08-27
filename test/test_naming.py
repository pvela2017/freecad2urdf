"""Plain-Python tests for utils/naming.py — no FreeCAD installation required.

Run with: pytest
"""

from freecad.freecad2urdf.utils.naming import urdf_safe_name


def test_passthrough_for_already_valid_name():
    assert urdf_safe_name('base_link') == 'base_link'


def test_replaces_whitespace():
    assert urdf_safe_name('my link 1') == 'my_link_1'


def test_replaces_punctuation():
    assert urdf_safe_name('arm-joint.2') == 'arm_joint_2'


def test_prefixes_leading_digit():
    assert urdf_safe_name('1link') == '_1link'


def test_strips_surrounding_whitespace():
    assert urdf_safe_name('  base  ') == 'base'


def test_empty_string_falls_back_to_unnamed():
    assert urdf_safe_name('') == 'unnamed'


def test_all_invalid_chars_falls_back_to_unnamed():
    assert urdf_safe_name('   ') == 'unnamed'
