"""FreeCAD-facing inertia calculation: bridges a Link's `Visual` and
material density to its `Mass`/`CenterOfMass`/`Ixx..Izz` properties.

The actual math (mass from volume x density, rescaling a unit-density
inertia tensor to a real mass) is pure and unit-tested independently in
`inertia/pure.py`. This module's only job is unit conversion: FreeCAD's
internal length unit is millimeters, so `Shape.Volume` is in mm^3 and
`Shape.MatrixOfInertia` (computed assuming density=1, i.e. "mass" = volume
numerically) has components in mm^5-equivalent units. Both are converted to
SI (m^3, m^5-equivalent) before handing off to the pure functions.
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc

from ..utils.fc_utils import xlink_global_shape
from ..utils.material_utils import density_kg_per_m3
from .pure import (
    InertiaComponents,
    mass_from_volume,
    scale_unit_density_inertia,
    shift_inertia_to_new_origin,
    sum_inertia_components,
)

DocumentObject = Any

_MM3_TO_M3 = 1e-9   # (1e-3 m)^3
_MM5_TO_M5 = 1e-15  # (1e-3 m)^5, matches the units of a volumetric (density=1) inertia tensor


def _matrix_to_components_m5(matrix: fc.Matrix) -> InertiaComponents:
    """Convert a `Shape.MatrixOfInertia` (in mm^5-equivalent) to `InertiaComponents` in
    m^5-equivalent.

    `fc.Matrix` stores the inertia tensor as `A[i][j] = -integral(x_i x_j)`
    off-diagonal and `A[i][i] = integral(x_j^2 + x_k^2)` on the diagonal,
    i.e. already in the sign/layout URDF's `<inertia>` element expects.
    """
    return InertiaComponents(
        ixx=matrix.A11 * _MM5_TO_M5, iyy=matrix.A22 * _MM5_TO_M5, izz=matrix.A33 * _MM5_TO_M5,
        ixy=matrix.A12 * _MM5_TO_M5, ixz=matrix.A13 * _MM5_TO_M5, iyz=matrix.A23 * _MM5_TO_M5,
    )


def _unit_density_components_m5(shape) -> InertiaComponents:
    """Return `shape`'s unit-density inertia tensor (m^5-equivalent), about its own center of mass.

    `Shape.MatrixOfInertia` works directly for a single solid, but not for
    a multi-solid compound (e.g. the result of a boolean fuse that didn't
    fully merge) - `AttributeError`. For that case, each solid's own tensor
    is shifted (parallel axis theorem) to the compound's overall center of
    mass and summed, matching the same "assume density=1" convention.
    """
    try:
        return _matrix_to_components_m5(shape.MatrixOfInertia)
    except AttributeError:
        pass

    compound_center = shape.CenterOfGravity
    per_solid = []
    for solid in shape.Solids:
        if solid.Volume <= 0:
            continue
        offset_m = tuple((c - r) * 1e-3 for c, r in zip(solid.CenterOfGravity, compound_center))
        own_tensor = _matrix_to_components_m5(solid.MatrixOfInertia)
        per_solid.append(
            shift_inertia_to_new_origin(own_tensor, solid.Volume * _MM3_TO_M3, offset_m),
        )
    return sum_inertia_components(per_solid)


def resolve_density(link: DocumentObject) -> float:
    """Return the density (kg/m^3) to use for `link`: its own, or its Robot's default.

    Raises `ValueError` if neither is set.
    """
    density_string = link.MaterialDensity or None
    if not density_string:
        robot = link.Proxy.get_robot(link)
        density_string = getattr(robot, 'MaterialDensity', None) if robot else None
    if not density_string:
        raise ValueError(
            f'Link "{link.Label}" has no material set (and neither does its '
            f'Robot\'s default) - use "Set Material" first.',
        )
    return density_kg_per_m3(density_string)


def compute_link_inertia(link: DocumentObject) -> None:
    """Compute and write `Mass`/`CenterOfMass`/`Ixx..Izz` for `link`, in place.

    Uses `link.Visual` as the mass-calculation source (see
    docs/architecture.md design decision #4 - `Collision` may be a
    simplified substitute and is not used here). Respects `SkipInertiaCalc`
    (leaves the link untouched) and `MassOverride` (keeps the user-entered
    `Mass`, rescaling inertia to it instead of to density x volume). Raises
    `ValueError` if `Visual` is unset or has no usable `Shape`, or (when
    not using `MassOverride`) if no material density can be resolved.
    """
    if link.SkipInertiaCalc:
        return
    # Resolved through the XLink path (if any) in global coordinates, so the
    # center of mass is right even for a part instanced via `App::Link`.
    shape = xlink_global_shape(link.Visual)
    if shape is None:
        raise ValueError(f'Link "{link.Label}" has no Visual with a solid shape.')
    volume_m3 = shape.Volume * _MM3_TO_M3
    unit_density_components = _unit_density_components_m5(shape)

    if link.MassOverride:
        mass_kg = float(fc.Units.Quantity(link.Mass).getValueAs('kg'))
    else:
        mass_kg = mass_from_volume(volume_m3, resolve_density(link))

    components = scale_unit_density_inertia(unit_density_components, mass_kg, volume_m3)

    link.Mass = fc.Units.Quantity(f'{mass_kg} kg')
    link.CenterOfMass = fc.Placement(shape.CenterOfGravity, fc.Rotation())
    link.Ixx, link.Iyy, link.Izz = components.ixx, components.iyy, components.izz
    link.Ixy, link.Ixz, link.Iyz = components.ixy, components.ixz, components.iyz


def _sync_robot_mass(robot: DocumentObject) -> None:
    """Set `robot.Mass` to the sum of its links' current `Mass` values."""
    total_mass_kg = sum(
        float(fc.Units.Quantity(link.Mass).getValueAs('kg'))
        for link in robot.Proxy.get_links(robot)
    )
    robot.Mass = fc.Units.Quantity(f'{total_mass_kg} kg')


def compute_robot_inertia(robot: DocumentObject) -> list[str]:
    """Run `compute_link_inertia` on every Link of `robot`, then aggregate `Robot.Mass`.

    Returns a list of error messages for links that failed (their
    Mass/inertia are left unchanged); does not raise, so one bad link
    doesn't stop the others from being calculated.
    """
    errors: list[str] = []
    for link in robot.Proxy.get_links(robot):
        try:
            compute_link_inertia(link)
        except ValueError as exc:
            errors.append(str(exc))

    _sync_robot_mass(robot)
    return errors


def compute_link_inertia_and_sync_robot(link: DocumentObject) -> list[str]:
    """Run `compute_link_inertia` on `link` alone, then resync its owning Robot's `Mass`.

    Returns a list of 0 or 1 error messages, mirroring `compute_robot_inertia`'s
    return-list-of-errors contract. On a `ValueError` from `compute_link_inertia`,
    the link's Mass/inertia are left unchanged and the Robot is NOT resynced.
    On success, looks up the owning Robot via `link.Proxy.get_robot(link)`; if
    there is no owning Robot (an ungrouped/standalone link), resync is skipped
    without error - only `_sync_robot_mass` is called when a Robot is found.
    """
    try:
        compute_link_inertia(link)
    except ValueError as exc:
        return [str(exc)]

    robot = link.Proxy.get_robot(link)
    if robot is not None:
        _sync_robot_mass(robot)
    return []
