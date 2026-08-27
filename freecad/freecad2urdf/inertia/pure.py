"""Pure inertia math: mass from volume x density, and rescaling an
inertia tensor computed at unit density to a real mass.

No `FreeCAD` import - unit-testable with plain `pytest`. All values here are
plain floats in consistent SI units (meters, kg, kg*m^2); converting from
FreeCAD's internal mm-based units happens in `calculator.py`, which is the
only place that needs to know about that.

Components are always the 6-tuple `(Ixx, Iyy, Izz, Ixy, Ixz, Iyz)`, matching
both URDF's `<inertia>` element and the `Link` object's property names.
"""

from __future__ import annotations

from typing import NamedTuple

Vec3 = tuple[float, float, float]


class InertiaComponents(NamedTuple):
    ixx: float
    iyy: float
    izz: float
    ixy: float
    ixz: float
    iyz: float


def mass_from_volume(volume_m3: float, density_kg_per_m3: float) -> float:
    """Return mass = volume x density."""
    return volume_m3 * density_kg_per_m3


def scale_unit_density_inertia(
        components_at_unit_density: InertiaComponents,
        mass_kg: float,
        volume_m3: float,
) -> InertiaComponents:
    """Rescale an inertia tensor computed at unit density to a real mass.

    A shape's inertia tensor scales linearly with density (mass), so a
    tensor computed assuming density=1 (where "mass" and volume are
    numerically equal) can be rescaled to any real mass by multiplying by
    `mass_kg / volume_m3`, without recomputing the underlying geometric
    integral. Returns all-zero components if `volume_m3` is zero or
    negative (a degenerate/empty shape).
    """
    if volume_m3 <= 0:
        return InertiaComponents(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    scale = mass_kg / volume_m3
    return InertiaComponents(*(c * scale for c in components_at_unit_density))


def shift_inertia_to_new_origin(
        components: InertiaComponents,
        mass: float,
        offset: Vec3,
) -> InertiaComponents:
    """Parallel axis theorem: shift a tensor from its own centroid to a point `offset` away.

    `offset` is `new_reference_point - centroid`. Used to combine several
    solids of a compound shape (whose `Shape.MatrixOfInertia` isn't directly
    available - see `calculator.py`) into one tensor about their shared
    center of mass: shift each solid's own tensor to that shared center,
    then sum with `sum_inertia_components`.
    """
    rx, ry, rz = offset
    return InertiaComponents(
        ixx=components.ixx + mass * (ry ** 2 + rz ** 2),
        iyy=components.iyy + mass * (rx ** 2 + rz ** 2),
        izz=components.izz + mass * (rx ** 2 + ry ** 2),
        ixy=components.ixy - mass * rx * ry,
        ixz=components.ixz - mass * rx * rz,
        iyz=components.iyz - mass * ry * rz,
    )


def sum_inertia_components(components_list: list[InertiaComponents]) -> InertiaComponents:
    """Sum a list of inertia tensors component-wise (they must already share a common reference
    point).
    """
    if not components_list:
        return InertiaComponents(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return InertiaComponents(*(sum(field) for field in zip(*components_list)))
