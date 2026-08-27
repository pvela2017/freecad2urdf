# Manual FreeCAD integration tests

`pytest` (`test/*.py` at the repo root) only covers the pure-Python parts of
this workbench — code with no `FreeCAD` import, testable without a FreeCAD
installation at all. Everything that touches actual FreeCAD objects
(`App::FeaturePython`, `Part::Box`, the GUI/Workbench machinery, document
save/reload) needs FreeCAD's own Python interpreter and modules, which a
plain `pytest` run doesn't have. The scripts in this directory cover that:

- **`smoke_check.py`** — headless (no GUI needed): creates a Robot/Link/Joint,
  exercises forward-kinematics placement resolution and kinematic-tree cycle
  detection.
- **`gui_smoke_check.py`** — needs the GUI stack (a display, or Qt's
  `offscreen` platform plugin): checks the workbench and its commands
  register, `ViewProvider`s attach and their icons resolve to real files, and
  that a Robot/Link/Joint document survives a save + reload round-trip (in
  particular, that `Joint.Parent`/`Joint.Child` — `App::PropertyLink`
  references to other custom objects — serialize and restore correctly).
- **`phase3_6_check.py`** — headless: collision-primitive generation,
  reading a real bundled `.FCMat` material card, inertia calculation
  (checked against the closed-form inertia of a cube, and — for a
  multi-solid compound shape — of a box made of two cubes), and a full
  URDF + Collada export (both an all-primitive robot and one with a
  non-primitive/mesh visual shape).
- **`ros_package_export_check.py`** — headless: the "Full ROS 2 package"
  export target (`export/ros_package_exporter.py:export_ros_package()`) —
  the basic package layout (`urdf/`, `package.xml`, `CMakeLists.txt`, no
  `launch/` unless requested), all 4 `IncludeRvizLaunch`/`IncludeGazeboLaunch`
  combinations (launch file presence, Python syntax, expected node package
  names, and `package.xml`'s `exec_depend` set), re-export idempotency (a
  hand-edited `package.xml`/launch file survives a re-export untouched while
  the `.urdf` is unconditionally regenerated), the `"../meshes/"` mesh path
  correction for a non-primitive/mesh visual round-tripping to a real file on
  disk, `ROSPackage` validation, and a regression guard that the plain "Just
  URDF + meshes" `export_robot()` path is unaffected.
- **`set_joint_origin_check.py`** — headless: the "Set Joint Origin" command
  (`is_assembly_joint()`/`set_joint_origin()` in
  `commands/cmd_set_joint_origin.py`) against a fake native Assembly-workbench
  joint object (a plain `App::FeaturePython` with `JointType`/`Reference1`/
  `Reference2`/`Placement1`/`Placement2` properties, built the same way
  `JointObject.py` does, since there's no dedicated Assembly-joint TypeId) —
  the guard-error path (missing `Reference2`/`Placement2`), the happy path via
  FreeCAD's own `UtilsAssembly.getJcsGlobalPlc()`, and both warn-but-proceed
  paths (mismatched reference, identity parent-link placement).
- **`set_link_check.py`** — headless: the "Set Link" command's pure
  `set_link()` (`commands/cmd_set_link.py`) — copying a stand-in assembly
  part's `Label` into a Link's `Label`/`Label2`/`LinkName` and assigning that
  part as both `Visual` and `Collision`, plus a re-run with a differently
  labeled part confirming every field is overwritten again rather than left
  stale.

## Running

```bash
# Headless
freecad.cmd test/manual/smoke_check.py            # FreeCAD via snap
FreeCADCmd test/manual/smoke_check.py              # FreeCAD via another install method
freecad.cmd test/manual/phase3_6_check.py
freecad.cmd test/manual/ros_package_export_check.py
freecad.cmd test/manual/set_joint_origin_check.py
freecad.cmd test/manual/set_link_check.py

# GUI (offscreen, no display required)
QT_QPA_PLATFORM=offscreen freecad test/manual/gui_smoke_check.py
```

Each script writes its results to a `*_result.txt` file next to itself
(e.g. `smoke_check_result.txt`) rather than printing them — with FreeCAD's
snap package specifically, the `freecad.cmd`/`freecad` launchers do not
reliably forward the script's stdout or exit code back to the calling shell,
so a file is the one thing proven to work across launchers. After running,
read the result file: every line is `OK ...` or `FAIL ...`, ending with
`RESULT: ALL PASSED` or `RESULT: FAILED`.

**Snap installs only**: FreeCAD's snap confinement can only see paths under
`$HOME` (plus a few standard system dirs) — invoking these scripts by a path
outside `$HOME` (e.g. under `/tmp`) fails silently (the process exits 0
having done nothing). Run them from a checkout under `$HOME`.

## Local dev setup

For either script to `import freecad.freecad2urdf`, FreeCAD needs this repo
on its module search path. The simplest way is a symlink into FreeCAD's
`Mod` directory pointing back at this repo, e.g. (paths vary by install
method):

```bash
ln -s /path/to/freecad2urdf ~/snap/freecad/common/Mod/freecad2urdf   # snap install
```

Restart FreeCAD (or just re-run the scripts above, which start a fresh
process each time) after making that link for the first time.
