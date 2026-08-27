"""ROS package helpers for URDF mesh URIs.

Deliberately has no `FreeCAD` import (unlike `fc_utils.py`) so it can be
unit-tested with plain `pytest`, without a FreeCAD installation — the same
testability principle the `urdf/` package (Phase 6) is built around.
"""

from __future__ import annotations

import re

_ROS_PACKAGE_NAME = re.compile(r'^[a-z][a-z0-9_]*$')

# The 3 mesh URI styles a URDF export can use, in the order offered to the
# user. Single source of truth - other modules (objects/robot.py's
# `MeshUriStyle` enumeration, commands/cmd_export_urdf.py's dialog) import
# this rather than hardcoding the literal strings.
MESH_URI_STYLES = ('Relative path', 'package://', 'file://$(find)')


def is_valid_ros_package_name(name: str) -> bool:
    """Return True iff `name` is a syntactically valid ROS package name.

    Must start with a lowercase letter, followed by any number of lowercase
    letters, digits, or underscores. An empty string returns False — callers
    must treat "no ROS package configured" as a separate case upstream,
    rather than passing `''` here expecting `True`.
    """
    return bool(_ROS_PACKAGE_NAME.match(name))


def mesh_uri(style: str, ros_package: str, relative_path: str) -> str:
    """Return the URDF mesh `filename` URI for `relative_path`, per `style`.

    `style` must be one of `MESH_URI_STYLES`:
    - `'Relative path'` returns `relative_path` unchanged, regardless of
      `ros_package` (even if it's non-empty).
    - `'package://'` returns `package://<ros_package>/<relative_path>`.
    - `'file://$(find)'` returns `file://$(find <ros_package>)/<relative_path>`
      (the ROS 1 roslaunch substitution-arg idiom).

    Validation of `ros_package` (`is_valid_ros_package_name()`) is
    advisory-only (a live UI warning) and is not enforced here - both
    package-relative styles build the URI verbatim from whatever
    `ros_package` is given.
    """
    if style == 'package://':
        return f'package://{ros_package}/{relative_path}'
    if style == 'file://$(find)':
        return f'file://$(find {ros_package})/{relative_path}'
    return relative_path
