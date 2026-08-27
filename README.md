<div align="center">

<img src="images/logo.png" alt="freecad2urdf logo" width="140">

# freecad2urdf

**Build a robot description straight from a FreeCAD Assembly and export it to URDF.**

[![FreeCAD](https://img.shields.io/badge/FreeCAD-Workbench-e2231a?logo=freecad&logoColor=white)](https://www.freecad.org)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white)](https://www.python.org)
[![Status](https://img.shields.io/badge/status-early%20development-yellow)](#status)

</div>

---

`freecad2urdf` is a FreeCAD workbench that turns an Assembly — Links, Joints, collisions,
materials, inertias — into a ready-to-use **URDF** description with **Collada (`.dae`)** meshes,
for use with ROS, Gazebo, RViz, and MoveIt. It runs inside FreeCAD as an Addon Manager workbench,
not as a standalone application.

The kinematic tree is not a bag of cross-referenced objects — it *is* the FreeCAD tree view:
a `Robot` contains one root `Link`, each `Link` contains its outgoing `Joint`s, and each `Joint`
contains its child `Link`. See [`docs/architecture.md`](docs/architecture.md) for the full design
rationale.

<p align="center">
  <img src="images/2urdf.png" alt="freecad2urdf workbench: robot tree view (Robot/Link/Joint) next to the assembled model" width="800">
</p>

## Features

**Object model**
- **Robot** — the top-level container. Holds export settings (`OutputPath`, `ROSPackage`, default
  material, mesh URI style, export target) and the base `Link`.
- **Link** — a node in the kinematic tree, with a `Visual` shape, a `Collision` shape, and an
  origin `Placement` (settable directly, or picked up from an assembly LCS/joint).
- **Joint** — connects a parent `Link` to a child `Link`. Supports every URDF joint type:
  `fixed`, `revolute`, `prismatic`, `continuous`, `planar`, `floating`.

**Toolbar / menu commands**
| Command | What it does |
|---|---|
| **New Robot** | Creates a `Robot` container with its base `Link`. |
| **New Joint** | Creates a `fixed` Joint (with a new child `Link`) under the selected `Link`; change `JointType` afterward. |
| **Set Joint Origin** | Sets a `Joint`'s origin from a selected Assembly-workbench joint, so existing assembly mates drive the URDF joint frames. |
| **Set Link** | Copies a selected assembly part's label into a `Link` and assigns it as that `Link`'s Visual and Collision shape — the fast path from "assembly part" to "URDF link". |
| **Collision: Box / Cylinder / Sphere** | Generates a simplified collision primitive anchored at a selected vertex or coordinate-system object, sized and oriented in a Task Panel. |
| **Set Material** | Assigns a material to the selected `Link` (or the `Robot`'s default) using FreeCAD's native `.FCMat` material cards. |
| **Calculate Inertia** | Computes mass, center of mass, and the inertia tensor from geometry + material — for one `Link`, or for every `Link` if a `Robot` is selected. |
| **Export URDF** | Runs the export described below. |

**Export**
- Primitive collision/visual shapes (`Part::Box`/`Cylinder`/`Sphere`) are written as native URDF
  `<box>`/`<cylinder>`/`<sphere>` geometry; anything else is exported as a `.dae` mesh (a compact,
  hand-rolled COLLADA 1.4.1 triangle mesh — no external mesh library dependency).
- Mesh `filename` URIs can be written as a relative path, `package://<ROSPackage>/...`, or
  `file://$(find <ROSPackage>)/...` (ROS 1 roslaunch style) — pick per export.
- Two export targets: **"Just URDF + meshes"** (writes `<output>/<robot>.urdf` + `<output>/meshes/`)
  or **"Full ROS 2 package"** (writes a complete, buildable `ament_cmake` package — `package.xml`,
  `CMakeLists.txt`, `urdf/`, `meshes/` — with optional `launch/rviz.launch.py` and
  `launch/gazebo.launch.py`).

## The export process, step by step

1. Build the robot: **New Robot**, then **New Joint** / **Set Link** to grow the tree, **Collision:
   Box/Cylinder/Sphere** for simplified collision geometry, **Set Material** and **Calculate
   Inertia** to fill in physical properties.
2. Select the `Robot` object and run **Export URDF**.
3. If `Robot.OutputPath` isn't already set, a directory picker asks where to write the output.
4. An options dialog asks for:
   - **Mesh URI style** (relative path / `package://` / `file://$(find)`) and, if a
     package-relative style is chosen, the **ROS package name**.
   - **Export target** — "Just URDF + meshes" or "Full ROS 2 package" — and, for the latter,
     whether to include the RViz and/or Gazebo launch files.
5. `freecad2urdf` walks the kinematic tree, converts every `Link`'s shapes and placements
   (mm → m, `Placement.Rotation` → URDF `rpy`), validates the assembled model (e.g. name
   collisions after URDF-safe sanitization), and writes the `.urdf` file, `meshes/*.dae`, and —
   for a full package — `package.xml`, `CMakeLists.txt`, and any requested launch files.
6. Errors (a malformed joint graph, a validation failure) are reported before anything is written,
   so a failed export never leaves a half-written package on disk.

## Video tutorial

<!-- TODO: replace with the actual YouTube link -->
[Watch the video walkthrough on YouTube](https://www.youtube.com/watch?v=qcDHWQ0_REU)

## Installation

**Requirements:** FreeCAD 1.0+, Python 3.11+.

### FreeCAD Addon Manager (recommended)

`freecad2urdf` isn't in the official Addon Manager index yet, so install it as a custom
repository — the same way [RobotCAD](https://github.com/drfenixion/freecad.robotcad) documents its
own install:

1. Open FreeCAD.
2. **Edit → Preferences → Addon Manager**.
3. Go to the **Custom repositories** section.
4. Click **+** and enter the repository URL
   `https://github.com/pvela2017/freecad2urdf`, branch `master`.
5. Click **OK** to save.
6. Open **Tools → Addon Manager**, search for **freecad2urdf**, and click **Install**.
7. Restart FreeCAD and select **freecad2urdf** from the workbench dropdown.

### Manual install (for development)

```bash
git clone https://github.com/pvela2017/freecad2urdf.git
cd freecad2urdf

# Symlink into FreeCAD's Mod directory so `import freecad.freecad2urdf` resolves.
# Snap FreeCAD (only sees paths under $HOME):
ln -s "$(pwd)" ~/snap/freecad/common/Mod/freecad2urdf

# Non-snap FreeCAD:
ln -s "$(pwd)" ~/.local/share/FreeCAD/Mod/freecad2urdf
```

Restart FreeCAD and select **freecad2urdf** from the workbench dropdown.

## Development

```bash
# Run the pure-Python test suite (no FreeCAD needed)
pytest

# Run a single test file / test
pytest test/test_urdf_xml_writer.py -v

# Lint
ruff check .
```

Tests under `test/` cover every code path with no `FreeCAD` import (`urdf/`, `inertia/pure.py`,
`export/collada_writer.py`, naming/material parsing). Anything touching real FreeCAD objects needs
FreeCAD's own interpreter — see [`test/manual/README.md`](test/manual/README.md).

## Acknowledgements

`freecad2urdf` was designed and implemented with the help of AI (Claude Code) — the object model,
export pipeline, and this documentation were authored in an AI-assisted development workflow.

Its design was informed by two existing, more mature projects — thank you to their authors and
contributors:

- **[RobotCAD](https://github.com/drfenixion/freecad.robotcad)** — a FreeCAD robotics workbench
  and the closest prior art: same host application, same language. Its link/joint object model,
  collision generation tools, material assignment, and inertia calculation were the reference point
  for doing this natively inside FreeCAD.
- **[SW2URDF](https://github.com/ros/solidworks_urdf_exporter)** — the original SolidWorks-to-URDF
  exporter. Reference for the overall link/joint export model and URDF writing.


## Status

Early development. Core object model (Robot/Link/Joint), collision generation, materials,
inertia calculation, and URDF/Collada export are implemented, including a full ROS 2 package
export format. Not yet published to the official FreeCAD Addon Manager index — install as a
custom repository (see [Installation](#installation)) in the meantime.
