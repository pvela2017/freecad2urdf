"""Plain-Python tests for inertia/pure.py — no FreeCAD installation required.

Validated against the closed-form inertia tensor of a solid cube of side
`a`, mass `m`, about its center with principal axes aligned to its edges:
Ixx = Iyy = Izz = (1/6) * m * a**2, and Ixy = Ixz = Iyz = 0 by symmetry.
"""

import pytest

from freecad.freecad2urdf.inertia.pure import (
    InertiaComponents,
    mass_from_volume,
    scale_unit_density_inertia,
)


def test_mass_from_volume():
    assert mass_from_volume(volume_m3=2.0, density_kg_per_m3=1000.0) == 2000.0


def test_mass_from_volume_zero_density():
    assert mass_from_volume(volume_m3=5.0, density_kg_per_m3=0.0) == 0.0


def test_cube_inertia_matches_closed_form():
    a = 2.0
    density = 1000.0
    volume = a ** 3
    mass = mass_from_volume(volume, density)

    # Tensor as FreeCAD's Shape.MatrixOfInertia would report it: computed at
    # unit density, so "mass" == volume numerically for this shape.
    unit_ixx = (1 / 6) * volume * a ** 2
    unit_density_tensor = InertiaComponents(unit_ixx, unit_ixx, unit_ixx, 0.0, 0.0, 0.0)

    result = scale_unit_density_inertia(unit_density_tensor, mass, volume)

    expected = (1 / 6) * mass * a ** 2
    assert result.ixx == pytest.approx(expected)
    assert result.iyy == pytest.approx(expected)
    assert result.izz == pytest.approx(expected)
    assert result.ixy == 0.0
    assert result.ixz == 0.0
    assert result.iyz == 0.0


def test_scale_is_independent_of_absolute_size():
    # Doubling the cube's density should exactly double every component.
    a = 1.5
    volume = a ** 3
    unit_ixx = (1 / 6) * volume * a ** 2
    tensor = InertiaComponents(unit_ixx, unit_ixx, unit_ixx, 0.0, 0.0, 0.0)

    result_1x = scale_unit_density_inertia(tensor, mass_from_volume(volume, 500.0), volume)
    result_2x = scale_unit_density_inertia(tensor, mass_from_volume(volume, 1000.0), volume)

    assert result_2x.ixx == pytest.approx(2 * result_1x.ixx)


def test_zero_volume_returns_zero_tensor():
    tensor = InertiaComponents(1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    result = scale_unit_density_inertia(tensor, mass_kg=0.0, volume_m3=0.0)
    assert result == InertiaComponents(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


def test_negative_volume_returns_zero_tensor():
    tensor = InertiaComponents(1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    result = scale_unit_density_inertia(tensor, mass_kg=1.0, volume_m3=-1.0)
    assert result == InertiaComponents(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
