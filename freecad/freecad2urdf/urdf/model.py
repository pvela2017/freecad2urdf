"""A plain-dataclass model of the subset of URDF this workbench exports.

Deliberately has no `FreeCAD` import (unlike `export/urdf_exporter.py`, which
builds this model from FreeCAD objects) so it - and `xml_writer.py`,
`validators.py` - are unit-testable with plain `pytest`, independent of a
FreeCAD installation. All lengths are in meters, angles in radians, mass in
kg, inertia in kg*m^2 - i.e. already in URDF's own units, not FreeCAD's
internal mm.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Union

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class Pose:
    """A URDF `<origin xyz="..." rpy="...">`: translation + roll/pitch/yaw (radians)."""

    xyz: Vec3 = (0.0, 0.0, 0.0)
    rpy: Vec3 = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Box:
    size: Vec3  # (x, y, z)


@dataclass(frozen=True)
class Cylinder:
    radius: float
    length: float


@dataclass(frozen=True)
class Sphere:
    radius: float


@dataclass(frozen=True)
class Mesh:
    filename: str  # e.g. 'package://my_robot/meshes/arm.dae', or a relative path
    scale: Vec3 = (1.0, 1.0, 1.0)


Geometry = Union[Box, Cylinder, Sphere, Mesh]


@dataclass(frozen=True)
class UrdfVisual:
    geometry: Geometry
    origin: Pose = field(default_factory=Pose)
    material_name: str | None = None


@dataclass(frozen=True)
class UrdfCollision:
    geometry: Geometry
    origin: Pose = field(default_factory=Pose)


@dataclass(frozen=True)
class UrdfInertial:
    mass: float
    origin: Pose
    ixx: float
    iyy: float
    izz: float
    ixy: float = 0.0
    ixz: float = 0.0
    iyz: float = 0.0


@dataclass(frozen=True)
class UrdfLink:
    name: str
    visual: UrdfVisual | None = None
    collision: UrdfCollision | None = None
    inertial: UrdfInertial | None = None


@dataclass(frozen=True)
class UrdfJoint:
    name: str
    type: str  # 'fixed' | 'revolute' | 'prismatic' | 'continuous' | 'planar' | 'floating'
    parent: str  # parent link name
    child: str  # child link name
    origin: Pose = field(default_factory=Pose)
    axis: Vec3 | None = None
    lower: float | None = None
    upper: float | None = None
    effort: float | None = None
    velocity: float | None = None
    # Corresponds to URDF's <mimic joint="..." multiplier="..." offset="..."> child of <joint>.
    mimic_joint: str | None = None
    multiplier: float = 1.0
    offset: float = 0.0


@dataclass(frozen=True)
class UrdfRobot:
    name: str
    links: list[UrdfLink] = field(default_factory=list)
    joints: list[UrdfJoint] = field(default_factory=list)
