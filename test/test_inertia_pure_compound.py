"""Plain-Python tests for the parallel-axis-theorem helpers in inertia/pure.py.

Validated by combining two identical unit-density cubes of side `a`,
side-by-side along X, and checking the sum matches the closed-form inertia
of a single solid box of size (2a, a, a) about its center:
Ixx = (1/12) m (Ly**2+Lz**2), Iyy = (1/12) m (Lx**2+Lz**2), Izz likewise.
"""

import pytest

from freecad.freecad2urdf.inertia.pure import (
    InertiaComponents,
    shift_inertia_to_new_origin,
    sum_inertia_components,
)


def test_zero_offset_leaves_tensor_unchanged():
    tensor = InertiaComponents(1.0, 2.0, 3.0, 0.4, 0.5, 0.6)
    result = shift_inertia_to_new_origin(tensor, mass=10.0, offset=(0.0, 0.0, 0.0))
    assert result == tensor


def test_two_cubes_combine_into_a_box():
    a = 1.0
    cube_mass = a ** 3  # unit density
    cube_ixx = (1 / 6) * cube_mass * a ** 2  # = Iyy = Izz for a cube about its own center

    cube_tensor = InertiaComponents(cube_ixx, cube_ixx, cube_ixx, 0.0, 0.0, 0.0)

    left = shift_inertia_to_new_origin(cube_tensor, cube_mass, offset=(-a / 2, 0.0, 0.0))
    right = shift_inertia_to_new_origin(cube_tensor, cube_mass, offset=(a / 2, 0.0, 0.0))
    combined = sum_inertia_components([left, right])

    box_mass = 2 * cube_mass  # box is (2a, a, a)
    expected_ixx = (1 / 12) * box_mass * (a ** 2 + a ** 2)
    expected_iyy = (1 / 12) * box_mass * ((2 * a) ** 2 + a ** 2)
    expected_izz = expected_iyy  # symmetric for this box

    assert combined.ixx == pytest.approx(expected_ixx)
    assert combined.iyy == pytest.approx(expected_iyy)
    assert combined.izz == pytest.approx(expected_izz)
    assert combined.ixy == pytest.approx(0.0, abs=1e-12)
    assert combined.ixz == pytest.approx(0.0, abs=1e-12)
    assert combined.iyz == pytest.approx(0.0, abs=1e-12)


def test_sum_of_empty_list_is_zero_tensor():
    assert sum_inertia_components([]) == InertiaComponents(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


def test_sum_of_single_tensor_is_itself():
    tensor = InertiaComponents(1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    assert sum_inertia_components([tensor]) == tensor
