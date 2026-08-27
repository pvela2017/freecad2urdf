# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A FreeCAD workbench (`freecad.freecad2urdf`) that builds a robot description — Links, Joints,
collisions, materials, inertias — from a FreeCAD Assembly and exports it to URDF + Collada (`.dae`)
meshes. It runs inside FreeCAD (as an Addon Manager workbench), not as a standalone application.

## Commands

```bash
# Run the pure-Python test suite (no FreeCAD needed)
pytest

# Run a single test file / test
pytest test/test_urdf_xml_writer.py
pytest test/test_urdf_xml_writer.py::test_some_case -v

# Lint (ruff is configured; line-length 100, target py311)
ruff check .
```

`pytest` only exercises `test/*.py` at the repo root — the code paths with **no `FreeCAD` import**
(`urdf/`, `inertia/pure.py`, `export/collada_writer.py`, naming/material parsing utils). Everything
that touches real FreeCAD objects (`App::FeaturePython`, `Part::Box`, the Workbench/GUI machinery,
document save/reload) needs FreeCAD's own Python interpreter and isn't reachable from plain `pytest`
— see `test/manual/README.md`. Those scripts (`smoke_check.py`, `gui_smoke_check.py`,
`phase3_6_check.py`) are run via `freecad.cmd test/manual/<script>.py` (or `FreeCADCmd`, or
`QT_QPA_PLATFORM=offscreen freecad ...` for the GUI one) and write `OK`/`FAIL` results to a
`*_result.txt` file next to themselves rather than stdout, because FreeCAD's snap launchers don't
reliably forward stdout/exit codes. **Snap FreeCAD can only see paths under `$HOME`** — run these
from a checkout under `$HOME`, not `/tmp`. For `import freecad.freecad2urdf` to resolve, symlink this
repo into FreeCAD's `Mod` directory (e.g. `ln -s $(pwd) ~/snap/freecad/common/Mod/freecad2urdf`).

## Architecture

`docs/architecture.md` is the authoritative design doc — read it for the full rationale, the ordered
phase/task breakdown, and ten numbered design-decision writeups (each with the tradeoff considered).
The summary below is the load-bearing structure.

### Object model: Robot → Link / Joint, all FreeCAD scripted objects

Three custom `App::FeaturePython` types live in `objects/`, each a thin `Proxy` class following the
`init_properties(obj)` / `onChanged` / matching `ViewProviderX` idiom, built on the shared
`ProxyBase` + `add_property()` helpers in `utils/fc_utils.py`:

- **`Robot`**, **`Link`**, and **`Joint`** are all created as `App::DocumentObjectGroupPython`
  specifically (not a plain `FeaturePython` + bolted-on `GroupExtensionPython`), and real FreeCAD
  `Group` containment — not a stored `Parent`/`Child` property anywhere — *is* the kinematic tree:
  `Robot.Group` holds exactly one `Link` (the base_link); a `Link.Group` holds zero or more `Joint`s
  (that link's outgoing joints); a `Joint.Group` holds exactly one `Link` (its child). There is no
  separate logical structure reconstructed from stored references — the tree view the user sees *is*
  the kinematic tree.
- **`Robot`** (`objects/robot.py`) — `get_root_link()` returns `Robot.Group`'s sole `Link`.
  `get_links()`/`get_joints()`/`build_kinematic_tree()` walk that nested structure depth-first from the
  root (`Robot.Group` → `Link.Group` → `Joint.Group` → `Link` → ...), same external contract as before
  (flat lists / `{link: [child_links]}`), still validating exactly one root and raising on cycles or a
  link reachable more than once.
- **`Link`** (`objects/link.py`) — holds `Visual`/`Collision`/`Origin` as `App::PropertyXLink`
  (not `PropertyLink` or `PropertyLinkGlobal` — verified both reject cross-document assembly geometry;
  `PropertyXLink` is FreeCAD's actual cross-document mechanism, same as `App::Link`). Its origin frame
  is `Placement`: authoritative/user-set for the root link, overwritten by `resolve_placement()` as
  `parent.Placement * incoming_joint.Origin` for every other link. `Origin` is a one-shot picking aid
  (assigning it copies its placement into `Placement`; it is *not* kept live in sync). `get_robot()`
  and `get_incoming_joint()` walk up via `get_container()` (an `InList` search for whichever object's
  `Group` contains this one) rather than reading a stored back-reference.
- **`Joint`** (`objects/joint.py`) — no `Parent`/`Child` properties at all (a deliberate divergence from
  both the RobotCAD reference and this project's own earlier `App::PropertyLink`-based design — see
  decision #3 in architecture.md). The parent link is implicit: `get_parent_link()` finds whichever
  `Link`'s `Group` contains this joint via `get_container()`. The child link is a computed accessor,
  not a stored/editable property: `get_child()` returns the sole `Link` nested in this joint's own
  `Group`, or `None`. `make_joint()` creates a `Joint` and its child `Link` together in one atomic call.
  `JointType` uses URDF's vocabulary verbatim (`fixed`/`revolute`/`prismatic`/`continuous`/`planar`/
  `floating`).

No dedicated collision or material `DocumentObject` types: collision primitives are plain
`Part::Box`/`Cylinder`/`Sphere` sized from a selection's bounding box (`commands/cmd_collision_*.py` +
shared `commands/_collision.py`) and assigned into `Link.CollisionShape`; materials reuse FreeCAD's
native `.FCMat` card format + stock `MaterialEditor`, with only a path/density string cached on `Link`.

### Package layout — why it's split this way

Deliberately split by concern (`objects/`, `commands/`, `urdf/`, `export/`, `inertia/`, `utils/`)
rather than one flat directory, specifically to avoid the reference RobotCAD workbench's drift into
55 files in one package with several 1000+ LOC modules. Two boundaries matter most:

- **`urdf/` (model.py, xml_writer.py, validators.py) has zero `FreeCAD`/`FreeCADGui` imports.**
  `UrdfRobot`/`UrdfLink`/`UrdfJoint`/`UrdfInertial`/`UrdfVisual`/`UrdfCollision`/geometry dataclasses
  are pure Python, testable with plain `pytest` outside FreeCAD entirely. `export/urdf_exporter.py` is
  the only place that bridges FreeCAD `DocumentObject`s into this model (unit conversion mm→m,
  placement composition, primitive-vs-mesh geometry dispatch) — new URDF-shape logic belongs in
  `urdf/`, new FreeCAD-object-reading logic belongs in `export/`.
- **`export/collada_writer.py` is a minimal hand-rolled COLLADA 1.4.1 writer, not `pycollada`.** A
  runtime pip dependency into FreeCAD's bundled interpreter was judged not worth it for what URDF mesh
  consumers (RViz/Gazebo/MoveIt) actually need: a single untextured triangle mesh, no materials, no
  normals. Fully unit-tested via `test/test_collada_writer.py`. `export/dae_exporter.py` handles the
  FreeCAD-shape-to-triangles side and calls into it.

### Two-file GUI bootstrap (standard FreeCAD workbench pattern)

`freecad/freecad2urdf/__init__.py` is headless-safe (importable from a console with no GUI) and only
exposes `__version__`. `init_gui.py` is GUI-only: FreeCAD imports it solely when the GUI is up. It
imports every `commands/cmd_*.py` module purely for the side effect of their module-level
`fcgui.addCommand(...)` call, then defines the `Freecad2UrdfWorkbench(fcgui.Workbench)` class and
calls `fcgui.addWorkbench(...)`. Each `commands/cmd_*.py` file is a single `Gui::Command`-style class
(`GetResources()`/`Activated()`/`IsActive()`). Adding a new command means: write `cmd_new_thing.py`,
add its import + name to the `_COMMANDS` list in `init_gui.py`.

### Export flow

`commands/cmd_export_urdf.py` → `export/urdf_exporter.py:export_robot()`:
1. `robot.Proxy.build_kinematic_tree(robot)` — fails fast before any file I/O if the joint graph is
   malformed.
2. `build_urdf_robot()` walks links/joints, converting each `Link`'s `VisualShape`/`CollisionShape`
   into a `urdf.model.Geometry`: `Part::Box/Cylinder/Sphere` inline as native URDF primitives
   (`_primitive_geometry()` handles the FreeCAD-corner-anchored vs. URDF-centered origin reconciliation
   per shape type), anything else exports a `.dae` mesh via `dae_exporter.export_mesh()` and is
   referenced by relative `meshes/<name>.dae` path. All positions/lengths convert mm → m
   (`_MM_TO_M`); rotations go through `Placement.Rotation.toEuler()` → radians for URDF's `rpy`.
3. `urdf.validators.validate()` runs against the assembled pure model (e.g. name collisions after
   URDF-safe sanitization) — errors here also abort before writing.
4. `urdf.xml_writer.write()` produces `<output_dir>/<robot_name>.urdf`; meshes land in
   `<output_dir>/meshes/`.

`Robot.ExportTarget` selects between two export orchestrators, both reachable from the same
`commands/cmd_export_urdf.py` dialog:

- **`'Just URDF + meshes'`** (default) — the flow above, unchanged: `export/urdf_exporter.py:
  export_robot()` writes `<output_dir>/<robot_name>.urdf` + `<output_dir>/meshes/`, nothing else.
- **`'Full ROS 2 package'`** — `export/ros_package_exporter.py:export_ros_package()` builds a minimal
  buildable `ament_cmake` package under `<workspace_dir>/<robot.ROSPackage>/`: the URDF/meshes land in
  `urdf/`/`meshes/` subdirectories (reusing `build_urdf_robot()`/`xml_writer.write()` from
  `urdf_exporter.py`, with mesh URIs adjusted via `full_package_mesh_path_prefix()` since `urdf/` now
  sits one level below `meshes/`), plus a generated `package.xml` and `CMakeLists.txt`, and optionally
  `launch/rviz.launch.py`/`launch/gazebo.launch.py` when `Robot.IncludeRvizLaunch`/`IncludeGazeboLaunch`
  are set. The text of `package.xml`/`CMakeLists.txt`/the launch files is generated by the pure,
  FreeCAD-free `urdf/ros_package_files.py` (same testability rationale as `urdf/` proper — unit-tested
  in `test/test_ros_package_files.py` with no FreeCAD needed); `ros_package_exporter.py`'s own job is
  only deciding what to write where. `package.xml`/`CMakeLists.txt` are fully derived from `Robot`
  properties, so they're unconditionally regenerated on every export (no stale exec_depends/install
  rules after flipping a launch option on in a re-export); the launch `.py` files are write-if-absent,
  so hand-edits to those survive a re-export.

This is still a deliberately minimal package, not a full RobotCAD-style skeleton — no rviz config
files, no controller YAML, no world files, no xacro macro composition; see decision #6 in
`docs/architecture.md` for the full history of what's in scope, what moved from deferred to
implemented, and what's still out of scope and why.

### `references/`

`references/solidworks_urdf_exporter` (SW2URDF, C#) and `references/freecad.robotcad` (RobotCAD, the
closest prior art — same host app, same language) are cloned locally **for study only**, gitignored,
not vendored. `docs/architecture.md`'s "Research summary" section documents what was learned from
each and exactly where this project's design agrees with or diverges from RobotCAD's. Don't import
code from `references/` — treat it as read-only research material.

## Workflow (always, for any request)

1. Run the `grill-me` skill to interview the user first.
2. software-architect plan and delegates.
3. python-developer implement on a dev branch.
4. qa-engineer reviews the PR until approved and validates, files GitHub issues.
5. software-architect merges to `main`.

## Subagent pipeline

This repo defines three project subagents in `.claude/agents/` meant to be used as a pipeline —
`software-architect` (plans; may itself dispatch up to 5 `python-developer` subagents in parallel for
independent subtasks) → `python-developer` (implements) → `qa-engineer` (reviews, writes/runs tests,
and gates: any finding must go back to `python-developer` and be fixed before the change is considered
done). Full handoff details are in `.claude/agents/CLAUDE.md`.
