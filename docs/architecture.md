# Architecture Plan: `freecad2urdf` Workbench

Produced by studying two reference projects:

- `solidworks_urdf_exporter` (SW2URDF) — a C# SolidWorks add-in. Studied purely as a domain-model/export-logic reference, not for implementation.
- `freecad.robotcad` (RobotCAD) — an existing full-featured FreeCAD Python workbench doing robot/link/joint/collision/material/inertia/URDF export natively in FreeCAD. This is the primary, directly relevant reference (same host app, same language).

## Research summary

**RobotCAD** (`freecad/cross/`, ~20.7k LOC across ~55 modules):

- **Packaging**: `package.xml` (Addon Manager metadata: `<workbench><classname>CrossWorkbench</classname><subdirectory>freecad/robotcad</subdirectory></workbench>`), `setup.py` (setuptools, `packages=['freecad', 'freecad.cross']`, `freecad/` as a namespace package), `MANIFEST.in` (`recursive-include resources *`). Two-file GUI bootstrap: `freecad/cross/__init__.py` (non-GUI init: dependency bootstrap, pip-installs PyPI deps into `~/.local/share/FreeCAD/AdditionalPythonPackages/pyXY`, registers `fc.addImportType`) and `freecad/cross/init_gui.py` (GUI-only: imports every `ui/command_*.py` module for side-effect `fcgui.addCommand(...)` registration, defines the `Workbench` subclass with `appendToolbar`/`appendMenu`, `fcgui.addWorkbench(...)`).
- **Object model**: `link.py`/`joint.py`/`robot.py`/`attached_collision_object.py` are pure type stubs — real logic lives in matching `*_proxy.py` files (`link_proxy.py` 1012 LOC, `joint_proxy.py` 807 LOC, `robot_proxy.py` 2235 LOC). Each follows the standard FreeCAD scripted-object idiom: `__init__(obj)` → `init_extensions` (`App::GroupExtensionPython`) → `init_properties` (via a shared `add_property(obj, type, name, category, help, default)` helper in `freecad_utils.py:278`) → `onChanged`/`onBeforeChange`/`onDocumentRestored`/`execute`, plus a matching `_ViewProviderX`. A shared `ProxyBase` ABC (`freecad_utils.py:982`) gives `is_execute_ready()` guard checks.
- **Link** (`link_proxy.py:159`): `Real` (true CAD geometry, `App::PropertyLinkListGlobal`), `Visual`, `Collision` (same type — these may be simplified substitutes for export), `Mass`, `CenterOfMass`/`CenterOfMassGlobalCoords` (`App::PropertyPlacement`), `Ixx..Izz` (`App::PropertyFloat`, kg·m²), `Placement` (robot-frame placement, driven by the joint chain), `MountedPlacement` (offset between actual geometry position and nominal joint-frame — for imported STEP/mesh already at "assembled" position), `MaterialCardName/Path`, `MaterialDensity`, `MaterialNotCalculate`, `CalculateInertiaBasedOnMass`. Link is itself a `Group`: it auto-generates internal `App::Link` "shadow" objects (`update_fc_links()`) wrapping Real/Visual/Collision so the link can move/hide them per display mode (`ShowReal/ShowVisual/ShowCollision`) without touching the original geometry's placement.
- **Joint** (`joint_proxy.py:38`): `Type` (`App::PropertyEnumeration`, `['fixed','prismatic','revolute','continuous','planar','floating']` — exactly URDF's set). **Notable**: `Parent`/`Child` are `App::PropertyEnumeration` holding the link's **name string**, not object links — `onBeforeChange`/`onChanged` on both Link and Joint manually keep these strings in sync on rename (`link_proxy.py:353-386`), which is a real source of bugs listed in RobotCAD's own `TODO`. `Origin` (`App::PropertyPlacement`, relative to parent link), `LowerLimit/UpperLimit/Effort/Velocity`, `Mimic/MimickedJoint/Multiplier/Offset`, `Position` (read-only current value).
- **Robot** (`robot_proxy.py`): flat `Group` holding Link and Joint objects as **siblings**, not a nested tree — the kinematic tree is reconstructed on demand by walking `joint.Parent`/`joint.Child` name strings (`get_chain`, `get_root_link` in `wb_utils.py`). Also: `OutputPath`, robot-level default `MaterialCardName/Path/Density`, `RobotType`, `Mass`, `CenterOfMassGlobalCoords`.
- **Materials**: reuses FreeCAD's native Material Card format (`.FCMat` YAML, `resources/materials/Standard/...`, e.g. `ABS-Generic.FCMat` → `Models.LinearElastic.Density: "1060 kg/m^3"`) and FreeCAD's built-in `MaterialEditor` dialog (`ui/command_set_material.py`), rather than a bespoke picker.
- **Inertia** (`ui/command_calculate_mass_and_inertia.py`): builds a temp compound from `link.Real` (zeroing placement first), reads `Shape.CenterOfMass`, `Shape.MatrixOfInertia`, `Shape.Volume` via helpers in `freecad_utils.py` (`center_of_gravity_mm`, `matrix_of_inertia`, `volume_mm3`, `correct_matrix_of_inertia` — rescales the unit-density volumetric tensor to real mass), multiplies volume × material density → `Mass`, writes `Ixx..Izz`; a second pass aggregates `robot.Mass` and `robot.CenterOfMassGlobalCoords`. Fallback `CalculateInertiaBasedOnMass` lets the user type `Mass` directly and back-computes inertia from the shape's volumetric tensor.
- **Collision generation**: one command per primitive (`command_box_from_bounding_box.py`, `..._sphere_from_bounding_box.py`, `..._cylinder_{x,y,z}_aligned_from_bounding_box.py`), all via a shared `createBoundObjects(createBoundFunc=...)` helper that creates a `Part::Box/Cylinder/Sphere` sized to the selection's bounding box and links it into `link.Collision`; plus `command_simplify_mesh.py` (shells out to the external **V-HACD** binary for convex decomposition) and `command_create_collision_copy_obj.py` (plain geometric copy).
- **LCS**: RobotCAD does **not** give `Link` a literal LCS property — a link's frame is `Placement`, computed by forward kinematics through the joint chain from `joint.Origin`; `MountedPlacement` is the correction offset. `command_new_lcs_at_robot_link_body.py` lets a user drop a `PartDesign::CoordinateSystem` "orienteer" as a picking aid, consumed by "Set Placement" commands that copy its placement onto a joint/link — it's a helper object, not a stored link property.
- **Export**: `robot_proxy.export_urdf()` builds the `<robot>` root, appends `link.Proxy.export_urdf(...)` and `joint.Proxy.export_urdf()` per object, then writes a full ROS 2 package skeleton from templates (`resources/templates/`: `package.xml`, `CMakeLists.txt`, `launch/*.launch.py`, `rviz/*.rviz`, `urdf/*.xacro`). Per-link geometry export (`urdf_utils.py:733`) inlines `<geometry><box.../></geometry>` for primitives, else references a `<mesh filename="package://.../meshes/X.dae"/>`. `.dae` writing (`mesh_utils.py:save_mesh_dae()`) deep-copies the shape into a temp document and calls a **vendored** Collada exporter (`import_dae.py`, 350 LOC) — not FreeCAD's stock Mesh-workbench exporters. Reading `.dae` reuses the BIM workbench's importer.
- **Commands**: one `Gui::Command`-style class per `ui/command_*.py` file (`GetResources()/Activated()/IsActive()`), registered via `fcgui.addCommand('Name', Instance())` at import time; `init_gui.py` imports every module and lists command names in `toolbar_commands`/`menu_commands`. Icons: flat `resources/icons/*.svg`.

**SW2URDF** (`SW2URDF/URDF/`) is a much smaller, cleaner pure URDF domain model, useful conceptually despite being C#/SolidWorks:

- `URDFElement.cs` (213 LOC): a generic self-serializing tree node — every URDF XML tag (`Robot`, `Link`, `Joint`, `Inertial`, `Mass`, `Inertia`, `Origin`, `Visual`, `Collision`, `Geometry`, `Mesh`, `Material`, `Axis`, `Limit`, `Mimic`, `Dynamics`, `Calibration`, `SafetyController`) subclasses `URDFElement`, declares its `Attributes`/`ChildElements` in its constructor, and gets `WriteURDF()`, `AreRequiredFieldsSatisfied()`, `ElementContainsData()` for free. A schema-mirroring object model fully decoupled from the CAD host — unlike RobotCAD's ad hoc `ElementTree` building inside free functions.
- `LinkNode.cs`: a tree wrapper with `Parent`/`Children` **object references** (not name strings) for the GUI tree, rebuilt into the flat `Link.Children` list on save.
- Inertia comes from SolidWorks' `GetMassProperties` API — conceptually identical to RobotCAD's `Shape.MatrixOfInertia`/`Shape.CenterOfMass`, just a different CAD kernel.

## 1. Directory / package structure

```
freecad2urdf/                              # repo root
├── package.xml                            # Addon Manager metadata
├── README.md
├── LICENSE
├── setup.py                               # setuptools, packages=['freecad', 'freecad.freecad2urdf']
├── MANIFEST.in                            # recursive-include resources *
├── pyproject.toml                         # ruff/black + pytest config
├── .pre-commit-config.yaml
├── freecad/
│   └── freecad2urdf/
│       ├── __init__.py                    # non-GUI init (safe to import headless)
│       ├── init_gui.py                    # Workbench class + command imports (GUI-only)
│       ├── version.py
│       │
│       ├── objects/                       # DocumentObject property/behavior definitions ("proxies")
│       │   ├── robot.py                   # RobotProxy + ViewProviderRobot
│       │   ├── link.py                    # LinkProxy + ViewProviderLink
│       │   └── joint.py                   # JointProxy + ViewProviderJoint
│       │
│       ├── commands/                      # one Gui::Command-style class per file
│       │   ├── cmd_new_robot.py
│       │   ├── cmd_new_link.py
│       │   ├── cmd_new_joint.py
│       │   ├── cmd_set_visual.py
│       │   ├── cmd_set_collision.py
│       │   ├── cmd_set_lcs.py
│       │   ├── cmd_collision_box.py
│       │   ├── cmd_collision_cylinder.py
│       │   ├── cmd_collision_sphere.py
│       │   ├── cmd_simplify_mesh.py       # v2 (V-HACD), not v1
│       │   ├── cmd_set_material.py
│       │   ├── cmd_calculate_inertia.py
│       │   └── cmd_export_urdf.py
│       │
│       ├── urdf/                          # PURE PYTHON, no FreeCAD imports — unit-testable standalone
│       │   ├── model.py                   # dataclasses: UrdfRobot, UrdfLink, UrdfJoint, UrdfInertial,
│       │   │                               #   UrdfVisual, UrdfCollision, UrdfGeometry (Box/Cylinder/Sphere/Mesh), UrdfMaterial
│       │   ├── xml_writer.py              # model -> ElementTree -> pretty .urdf file
│       │   └── validators.py              # required-field checks, name sanitization
│       │
│       ├── export/                        # FreeCAD-facing orchestration (bridges FC objects -> urdf/ model)
│       │   ├── urdf_exporter.py
│       │   └── dae_exporter.py
│       │
│       ├── inertia/
│       │   └── calculator.py              # Shape mass-props -> Mass/CoM/Ixx../Izz, robot-level aggregation
│       │
│       ├── utils/
│       │   ├── fc_utils.py                # add_property(), ProxyBase, type-checks, URDF-safe naming
│       │   └── placement_utils.py         # placement chain helpers
│       │
│       └── resources/
│           ├── icons/*.svg
│           ├── ui/*.ui
│           └── templates/                 # optional ROS package skeleton (v2)
│
├── test/                                  # pytest
│   ├── test_urdf_model.py                 # pure-python, no FreeCAD needed
│   ├── test_inertia_calculator.py
│   └── test_export_roundtrip.py
│
├── docs/
    └── architecture.md                    # this document
```

Deliberate divergence from RobotCAD's flat `freecad/cross/*.py` (55 files in one directory, several files 1000-2000+ LOC): splitting into `objects/`, `commands/`, `urdf/`, `export/`, `inertia/`, `utils/` subpackages. RobotCAD's own `notes.md`/`TODO` implicitly complain about the resulting complexity ("port all proxies to fpo.py", "manage view objects ourselves"); our v1 scope is a fraction of RobotCAD's (no ROS-controllers/sensors/xacro/workcell/IK/planning-scene), so clear module boundaries cost little now and prevent the same drift. The `urdf/` package is deliberately kept 100% free of `FreeCAD`/`FreeCADGui` imports, inspired by SW2URDF's `URDFElement` tree — this makes URDF/XML-writing logic testable with plain `pytest` outside FreeCAD, unlike RobotCAD's `urdf_utils.py` (947 LOC, tightly coupled to `fc.Placement`/`fc.DocumentObject`).

## 2. Core object model

All objects are FreeCAD scripted objects (`App::FeaturePython` + Python `Proxy`), each with a matching `ViewProviderX`, using the `add_property()` + `ProxyBase.is_execute_ready()` idiom from RobotCAD's `freecad_utils.py`.

### 2.1 `FreecadUrdf::Robot` (top-level container)

`App::DocumentObjectGroupPython` (FreeCAD's native scripted-group type — nests its `Group`
children under it in the tree view automatically, unlike a plain `App::FeaturePython` with a
bolted-on `App::GroupExtensionPython`).

| Property | Type | Notes |
|---|---|---|
| `Group` | (native Group) | Contains exactly one Link (the base_link), plus optionally other non-kinematic content (e.g. collision primitives, an organizational Group) that tree traversal ignores and that does not trigger the Group-shape validation error — the FreeCAD tree-view nesting *is* the kinematic tree now; nothing is reconstructed from stored Parent/Child properties |
| `OutputPath` | `App::PropertyPath` | Target export directory |
| `RobotName` | `App::PropertyString` | Used as `<robot name="...">`; defaults to `Label`, sanitized at export |
| `DefaultMaterial` | path to `.FCMat` | Fallback material when a Link has none set — reuse FreeCAD's native Material system |
| `Mass` | `App::PropertyQuantity` (read-only) | Sum of link masses, computed by inertia calculation |
| root link | derived, not stored | `Robot.Group`'s sole Link — i.e. `Robot.Proxy.get_root_link()` |

Every other Link in the robot is nested several levels deeper: a `Link.Group` holds zero or more
Joints (that link's outgoing joints), and each `Joint.Group` holds exactly one Link (its child) —
see §2.2/§2.3.

Proxy methods: `get_links()`, `get_joints()`, `get_root_link()`, `build_kinematic_tree()`,
`export_urdf()` — same names and external contract as before (flat lists / `{link: [child_links]}`
with cycle/multi-parent validation), but now computed by walking the real nested Group structure
(`Robot.Group` → `Link.Group` → `Joint.Group` → `Link` → ...) instead of being reconstructed from
stored `Parent`/`Child` references.

### 2.2 `FreecadUrdf::Link`

`App::DocumentObjectGroupPython`, same rationale as Robot (§2.1). `Link.Group` holds this link's
outgoing Joints — the joints connecting it to its child links, one nesting level down. (This is
unrelated to the shadow-`App::Link` display-proxy question deferred in decision #8 — that's about
per-link *view* machinery, not the kinematic-tree structure.)

| Property | Type | Notes |
|---|---|---|
| `VisualShape` | `App::PropertyLink` | Reference to existing FreeCAD geometry used as URDF `<visual>` |
| `CollisionShape` | `App::PropertyLink` | Geometry (possibly simplified) used as URDF `<collision>`; may equal `VisualShape` until a simplified one is generated |
| `Lcs` | `App::PropertyLink` to a coordinate-system object, or `App::PropertyPlacement` | The link's origin/frame — see decision #2, a deliberate divergence from RobotCAD |
| `Placement` | `App::PropertyPlacement` | Resolved global placement, recomputed from the parent joint chain |
| `Mass` | `App::PropertyQuantity` (kg) | From inertia calculator, or user-entered if `MassOverride` |
| `CenterOfMass` | `App::PropertyPlacement` | Position + orientation relative to `Lcs` |
| `Ixx,Iyy,Izz,Ixy,Ixz,Iyz` | `App::PropertyFloat` (kg·m²) | URDF's `<inertia>` layout exactly |
| `MaterialCardPath` | `App::PropertyPath` | Path to `.FCMat`, set via FreeCAD's stock `MaterialEditor` |
| `MaterialDensity` | `App::PropertyString` | Cached quantity string (e.g. `"1060 kg/m^3"`), re-read from the card at calc time |
| `MassOverride` | `App::PropertyBool` | If true, typed `Mass` wins; inertia back-computed from the shape's unit-density tensor |
| `SkipInertiaCalc` | `App::PropertyBool` | Link left for manual inertia entry |

Proxy methods: `get_robot()`, `get_parent_joint()`, `get_child_joints()`, `resolve_placement()` (walk chain from root), `export_urdf_link()` (returns a `urdf.model.UrdfLink`).

### 2.3 `FreecadUrdf::Joint`

`App::DocumentObjectGroupPython` — `Joint.Group` holds exactly one Link, this joint's child (see
the prose note below the table); the parent link is not stored anywhere.

| Property | Type | Notes |
|---|---|---|
| `JointType` | `App::PropertyEnumeration` | `['fixed','revolute','prismatic','continuous','planar','floating']` |
| `Origin` | `App::PropertyPlacement` | Joint frame relative to parent link's `Lcs` |
| `Axis` | `App::PropertyVector` | Hidden/meaningless for `fixed`/`floating` |
| `LowerLimit`, `UpperLimit` | `App::PropertyFloat` | Only relevant for prismatic/revolute |
| `Effort`, `Velocity` | `App::PropertyFloat` | URDF `<limit>` |
| `MimicJoint` | `App::PropertyLink` to a Joint | Presence (non-`None`) is the mimic toggle; no separate bool |
| `Multiplier` | `App::PropertyFloat` | default 1.0 |
| `Offset` | `App::PropertyFloat` | FreeCAD-native units (deg/mm), not URDF-native (rad/m) — deliberate divergence from `LowerLimit`/`UpperLimit` |

There is no stored `Parent`/`Child` property (see design decision #3). The parent link is
implicit — `Joint.Proxy.get_parent_link(obj)` walks `obj.InList` for whichever Link's `Group`
contains this Joint. The child link is a computed accessor, not an editable property —
`Joint.Proxy.get_child(obj)` returns `obj.Group[0]` if present, else `None`. A Joint's child Link
is always created together with the Joint, in the same `make_joint()` call, so a Joint can never be
observably childless.

Proxy methods: `get_parent_link()`, `get_child()`, `export_urdf_joint()`, `is_fixed()`. Safety
controllers, calibration, dynamics are deferred (see §4.9).

### 2.4 Collision geometry — no new DocumentObject type

Mirror RobotCAD: box/cylinder/sphere-from-bbox commands create plain `Part::Box`/`Part::Cylinder`/`Part::Sphere` objects sized/placed from a selection's bounding box, and link them into `Link.CollisionShape`. No dedicated `CollisionShape` proxy class — the generation commands are pure geometry-generation + assignment, not a new object type.

### 2.5 Material — no new DocumentObject type

Use FreeCAD's built-in `.FCMat` card format + `MaterialEditor` dialog, storing only a path/cached-density string on `Robot`/`Link`. No custom material picker.

### 2.6 Inertia — computed data, not a separate object

A set of properties **on** `Link`, populated by a stateless calculator function (`inertia/calculator.py`) — no independent lifecycle apart from its link.

## 3. Ordered task breakdown

`[P]` marks tasks that can run in parallel with the previous one (independent files). Tasks are sized for one PR / one sitting.

**Phase 0 — Scaffolding**
1. Repo skeleton: `package.xml`, `setup.py`, `MANIFEST.in`, `freecad/__init__.py` (namespace pkg), `freecad/freecad2urdf/__init__.py`, `version.py`. No GUI code yet; verify it loads in console mode.
2. `init_gui.py`: empty `Workbench` subclass (`MenuText`, `Icon`, `Initialize()` with empty toolbar), `fcgui.addWorkbench(...)`. Verify the workbench appears in FreeCAD's dropdown.
3. `[P]` `utils/fc_utils.py`: port the `add_property()` helper and `ProxyBase` idiom.
4. `[P]` Placeholder icon set (robot/link/joint/collision/material/inertia/export) in `resources/icons/`.

**Phase 1 — Robot & Link (visual + collision + LCS)**
5. `objects/robot.py`: `RobotProxy` + `ViewProviderRobot`, minimal properties, `make_robot()` factory.
6. `commands/cmd_new_robot.py`: creates a Robot in the active document; wire into toolbar/menu.
7. `objects/link.py`: `LinkProxy` + `ViewProviderLink` with `VisualShape`, `CollisionShape`, `Lcs`/`Placement`, `MaterialCardPath`/`MaterialDensity` (inertia properties stubbed until Phase 3). `make_link(name, robot)` factory that adds the link to `robot.Group`.
8. `commands/cmd_new_link.py`: creates a Link, adds it to the selected (or only) Robot.
9. `commands/cmd_set_visual.py` / `cmd_set_collision.py`: assign current selection to `link.VisualShape` / `link.CollisionShape`. `[P]` with 10.
10. `[P]` `commands/cmd_set_lcs.py`: creates a `PartDesign::CoordinateSystem` at a picked face/edge/vertex and assigns it to `link.Lcs`, or lets the user set a `Placement` directly — decide per §4.2 before starting.
11. `Link.resolve_placement()` — walk from root through the joint chain (trivial until Phase 2 exists), keep `Link.Placement` in sync on recompute.

**Phase 2 — Joint (parent/child/type)**
12. `objects/joint.py`: `JointProxy` + `ViewProviderJoint`, all §2.3 properties, `make_joint(name, robot, parent_link, child_link)` factory.
13. `commands/cmd_new_joint.py`: select parent Link, select child Link, choose `JointType`, create the Joint, add to `robot.Group`.
14. `Robot.build_kinematic_tree()` — adjacency from `joint.Parent`/`joint.Child`, validating exactly one root, no cycles, no multi-parent links.
15. Wire joint creation into `Link.resolve_placement()` (task 11) so placements actually update from `joint.Origin` — the forward-kinematics propagation, the trickiest correctness-sensitive piece. Add a pure, pytest-able "compose N placements along a chain" function in `utils/placement_utils.py`.

**Phase 3 — Collision generation**
16. `commands/cmd_collision_box.py`: bbox-sized `Part::Box`, auto-assigned to `link.CollisionShape`.
17. `[P]` `commands/cmd_collision_cylinder.py` (one orientation for v1) and `cmd_collision_sphere.py` — same bbox-fit pattern.
18. Shared helper `utils/fc_utils.py::bounding_box_shape(objs, kind)` — extract before splitting 16/17 across parallel work, or accept some duplication and refactor after.

**Phase 4 — Material assignment**
19. `commands/cmd_set_material.py`: open FreeCAD's stock `MaterialEditor` (with a version-compatibility check — the Material Editor API changed around FC 1.1), write `Link.MaterialCardPath`/`MaterialDensity` on accept (or `Robot.DefaultMaterial` if a Robot was selected).
20. `[P]` Decide whether to ship a small curated `.FCMat` subset (`resources/materials/`) or just point users at FreeCAD's built-in library (recommended for v1 — see §4.5).

**Phase 5 — Inertia calculation**
21. `inertia/calculator.py`: `compute_link_inertia(shape, density_or_mass) -> (mass, center_of_mass, ixx..izz)` using `Shape.Volume`/`Shape.CenterOfMass`/`Shape.MatrixOfInertia`, adapted from RobotCAD's `freecad_utils.py` helpers. Decide `VisualShape` vs `CollisionShape` as the calc source first (§4.4).
22. `commands/cmd_calculate_inertia.py`: iterate all Links of the selected Robot, call the calculator, write `Mass`/`CenterOfMass`/`Ixx..Izz`, aggregate `Robot.Mass`. Handle `MassOverride`/`SkipInertiaCalc`.
23. `[P]` `test/test_inertia_calculator.py`: known analytic shapes (cube, cylinder) with closed-form inertia — no GUI dependency, can be developed alongside 21/22.

**Phase 6 — URDF + Collada export**
24. `urdf/model.py`: dataclasses (`UrdfRobot`, `UrdfLink`, `UrdfJoint`, `UrdfInertial`, `UrdfVisual`, `UrdfCollision`, `UrdfGeometry` subtypes, `UrdfMaterial`). Zero FreeCAD imports.
25. `[P]` `urdf/xml_writer.py`: model → `ElementTree` → pretty `.urdf` file. Pure Python, standalone-testable.
26. `[P]` `urdf/validators.py`: required-field checks, name sanitization.
27. `export/dae_exporter.py` + `export/collada_writer.py`: FreeCAD shape/mesh → tessellated triangles → a hand-rolled minimal COLLADA `.dae` file (not `pycollada` as originally planned — see design decision #7, revised during implementation).
28. `export/urdf_exporter.py`: bridges FreeCAD objects → `urdf.model` — inline `<geometry>` for `Part::Box/Cylinder/Sphere`, else call `dae_exporter` and reference the mesh by relative path; builds `UrdfJoint`s. Depends on 14 (kinematic tree), 21 (inertia), 24-27.
29. `commands/cmd_export_urdf.py`: file dialog for `OutputPath`, writes `<OutputPath>/<robot_name>.urdf` + `<OutputPath>/meshes/*.dae`. v1 does **not** need RobotCAD's full ROS-package/launch-file template machinery (§4.6).
30. `[P]` `test/test_export_roundtrip.py`: build a tiny 2-link/1-joint robot programmatically, export, re-parse the URDF XML, assert structure/values round-trip.

**Dependency summary**: Phase 0 blocks everything. Phase 1 blocks Phase 2, Phase 3, and Phase 4. Phase 2 blocks the placement-chain part of tasks 11/15 and all of Phase 6 (kinematic tree). Phase 4 blocks Phase 5 (needs density before mass calc). Phase 5 blocks Phase 6's `<inertial>` output only — the URDF model/writer (24-26) and geometry/joint XML shape can be built and tested with dummy inertia in parallel with Phase 5. Phase 3 and Phase 4 are mutually independent and can run in parallel once Phase 1 lands.

## 4. Design decisions, tradeoffs, and deferred scope

1. **Module layout split by concern, not RobotCAD's flat directory.** RobotCAD's 55 files in one package (several 1000-2000+ LOC) reflect years of scope creep (sensors, controllers, IK, planning scenes, xacro, workcells, KK-model import, dynamic-world-generation). Our v1 scope is a fraction of that, so `objects/`, `commands/`, `urdf/`, `export/`, `inertia/`, `utils/` subpackages cost little now and prevent the same drift.

2. **LCS as an explicit `Link.Lcs`/`Placement` property, not implicit forward-kinematics-only.** The biggest deliberate divergence from RobotCAD. RobotCAD has no literal "link origin" property — a link's frame is entirely derived from walking `joint.Origin` from the root, and LCS objects are just optional picking aids. The brief explicitly asks for each Link to have "an LCS (local coordinate system placement — the link's origin/frame)" as a first-class per-link concept, so v1 makes `Link.Lcs`/`Placement` directly settable (optionally backed by a `PartDesign::CoordinateSystem`), with the joint chain used only to compute each link's *global* placement from its local one. Tradeoff: sacrifices RobotCAD's "reposition all links from one Set-Placement click" workflow — acceptable to defer.

3. **Parent/child as FreeCAD `Group` containment, not a stored link property at all — one step further than a plain `App::PropertyLink`.** RobotCAD's string-name choice exists for cross-document/xacro/multi-robot composition — none of which is in v1 scope. `App::PropertyLink` references would already fix RobotCAD's rename-desync bug class by letting FreeCAD's dependency graph, undo/redo, and deletion handling do that work for free, but this design goes one step further: parent and child are *structural* rather than a stored property of either kind. `Joint.Group` holds exactly one Link (its child); a Link's own `Group` holds its outgoing Joints; and a joint's parent link is found by walking `InList` (`get_container()`) rather than stored anywhere. Rationale: (a) native tree-view nesting means there is no separate logical tree to keep in sync with what the user already sees in the model tree — they're the same structure; (b) atomicity — `make_joint()` creates a Joint and its child Link together, in one call, so there is no reachable intermediate state, even transiently, where a Joint exists without a child; (c) it keeps everything a stored `PropertyLink` was chosen for in the first place — FreeCAD's dependency graph, undo/redo, and deletion handling all still apply to `Group` containment. One caveat verified empirically (FreeCAD 1.1.1): `doc.removeObject()` on a Group-type object does *not* cascade-delete its `Group`'s children — deleting a parent Link leaves its descendant joints/links orphaned in the document, unreachable from the Robot's root, rather than deleting them or leaving dangling `Parent`/`Child` references to clean up. This design deliberately does not implement actual cascade-delete (real complexity for an edge case, and it would conflict with the "reactive validation, not hard blocks/automatic cleanup" philosophy used for the `Group` shape rules elsewhere). Instead, an orphaned subtree is structurally detected the next time the tree is walked — `Robot.get_links()`/`get_joints()`/`build_kinematic_tree()` raise a clear `ValueError` for a Joint left with no child Link, surfaced as an `ExportError` during export, or as the existing reactive `onChanged` `PrintError` at edit time — rather than silently producing broken output. Tradeoff: a Link's or Joint's position in the Group tree is now its only way of being found — there is no way to symmetrically query "every Joint in the document" without walking down from a Robot's root via `get_joints()`. This was already effectively the access pattern before (the earlier flat-`Group`-plus-`PropertyLink` design didn't support open-ended cross-document composition either), so it's a minor note, not a new regression. Revisit only if cross-document composition is added later.

4. **Mass-calc source shape: `VisualShape`, not `CollisionShape`.** RobotCAD has a third, separate `Real` slot as the accurate mass-calc source, distinct from `Visual`/`Collision` (which may be simplified export substitutes). Our v1 model only has two slots per the brief. Default: compute inertia from `VisualShape` (assumed accurate CAD geometry); `CollisionShape` is export-time-only bounding geometry. Document this assumption explicitly in code — it silently affects correctness.

5. **No bundled `.FCMat` material set for v1.** Rely on FreeCAD's system material library + stock `MaterialEditor`; RobotCAD's own bundled set is largely an overlay on FreeCAD's built-in cards. Add a small robot-specific set later only if users need materials not already present.

6. **URDF export scope: plain URDF + meshes only, not a full ROS 2 package skeleton — v1 decision, since revised.** RobotCAD's export writes `package.xml`, `CMakeLists.txt`, launch files, rviz configs, controller YAML, world files, xacro wrappers. The brief only asked for URDF + Collada meshes, so v1 deferred full package scaffolding entirely: it wrote `<output>/<robot>.urdf` + `<output>/meshes/*.dae` and stopped there, shrinking Phase 6 and removing a templating-engine dependency. A `Robot.ExportTarget` property was subsequently added with two options: `'Just URDF + meshes'` (the original v1 behavior, still the default, still `export/urdf_exporter.py:export_robot()`) and `'Full ROS 2 package'`, a minimal buildable `ament_cmake` package — `package.xml`, `CMakeLists.txt`, and optionally `launch/rviz.launch.py`/`launch/gazebo.launch.py` (gated by `Robot.IncludeRvizLaunch`/`IncludeGazeboLaunch`) — written by the new FreeCAD-aware orchestrator `export/ros_package_exporter.py:export_ros_package()`, with the file contents themselves generated by the pure, FreeCAD-free `urdf/ros_package_files.py` (so it stays unit-testable with plain `pytest`, same rationale as the rest of `urdf/`). This is still a deliberately minimal package, not RobotCAD's full skeleton: no rviz config files, no controller YAML, no world files, and — the load-bearing part of the original tradeoff — no templating-engine dependency was introduced (both the exporter and the content generators are plain Python string building, same style as `export/collada_writer.py`). Controller/sensor config, xacro macro composition, and world files remain deferred exactly as decision #9 describes; only `package.xml`/`CMakeLists.txt`/basic RViz-and-Gazebo launch files moved from "deferred" to "implemented."

7. **Collada writer: a minimal hand-rolled writer, not `pycollada` — revised from the original plan.** `pycollada` would need pip-installing into FreeCAD's own bundled Python interpreter at runtime (as RobotCAD does for its PyPI dependencies), and prototyping that during implementation wasn't a good use of the available time against verifying it actually works across FreeCAD installs. Since URDF mesh consumers (RViz, Gazebo, MoveIt) only need a single untextured triangle mesh — no materials, no normals (they compute their own) — `export/collada_writer.py` writes that minimal, valid COLLADA 1.4.1 subset directly via string templating, fully unit-tested (`test/test_collada_writer.py`) with no runtime dependency at all. Revisit only if a consumer is found that needs richer COLLADA features (multiple materials, texture coordinates, skinning) this subset doesn't cover.

8. **No shadow `App::Link` display-proxy trick for v1.** RobotCAD's Link auto-generates internal `App::Link` wrappers to move/hide Real/Visual/Collision per display mode without touching the original geometry's placement. Nontrivial machinery for a nice-to-have. v1 moves/hides the referenced objects directly, accepting that a link's geometry gets physically repositioned when its placement changes. Revisit only if user feedback demands non-destructive multi-mode visibility.

9. **Deferred out of scope entirely for v1** (present in RobotCAD, not requested by the brief): joint dynamics/safety-controller/calibration URDF tags, sensors (lidar/camera/ultrasound), ROS 2 controllers/broadcasters, planning-scene/MoveIt integration, xacro macro composition, "Workcell" multi-robot containers, URDF *import* (round-trip), Assembly4-to-robot conversion, IK solving, V-HACD mesh simplification (can follow once basic bbox-primitive collision generation works — self-contained, low risk to add later), SDF export. All are cleanly additive to the proposed object model (extra optional properties, or new sibling object types) and none require revisiting the core Robot/Link/Joint/Collision/Material/Inertia design.

10. **Property-editor-driven UX for v1, not custom task panels.** RobotCAD mixes both, but its `LinkProxy._ViewProviderLink.setEdit` is effectively a no-op stub and its `task_panel_link.ui`/`task_panel_robot.ui` files appear partially wired/leftover — in practice most editing happens through FreeCAD's built-in property editor. v1 should rely on the property editor initially and add a proper task panel later (e.g. for "New Joint: pick parent, pick child, pick type") only if that flow proves too clunky in practice.
