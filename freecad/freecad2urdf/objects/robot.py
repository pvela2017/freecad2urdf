"""The `Robot` scripted object: the top-level container for a robot description.

`Robot.Group` contains exactly one `Link` — the base_link — plus, optionally,
other non-kinematic content (e.g. collision primitives, or a plain FreeCAD
`Group` used purely for organization) that tree traversal ignores and that
does not trigger the Group-shape validation error. Every other `Link` in the
robot is nested several levels deeper: a `Link.Group` holds zero or more
`Joint`s (its outgoing joints), and each `Joint.Group` holds exactly one
`Link` (its child). This nested FreeCAD tree-view containment *is* the
kinematic tree — there is no separate logical structure reconstructed from
stored `Parent`/`Child` link references. See `docs/architecture.md` for the
rationale.

Created as `App::DocumentObjectGroupPython` (FreeCAD's native scripted-group
type) rather than a plain `App::FeaturePython` with a manually added
`App::GroupExtensionPython` — the native group type nests its `Group`
children under it in the tree view automatically; a `FeaturePython` with the
extension bolted on does not, without also extending the view provider.
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc

from ..urdf.ros_package import MESH_URI_STYLES, is_valid_ros_package_name
from ..urdf.ros_package_files import EXPORT_TARGETS
from ..utils.fc_utils import ProxyBase, add_property, is_link

DocumentObject = Any

# Mesh file formats the export command can write. A scaffold for future
# formats (e.g. STL) - there is exactly one legal value right now, and no
# format-dispatch logic exists anywhere else in the codebase for this yet.
EXPORT_FILE_FORMATS = ['Collada']


class Robot(ProxyBase):
    """Proxy (business logic) for the `Robot` `App::FeaturePython` object."""

    Type = 'Freecad2Urdf::Robot'

    def init_properties(self, obj: DocumentObject) -> None:
        # obj is an App::DocumentObjectGroupPython (see make_robot() below),
        # which already has a Group property with tree-view nesting built
        # in - no App::GroupExtensionPython needed here.
        add_property(
            obj, 'App::PropertyString', 'RobotName',
            'The name written as `<robot name="...">` in the exported URDF. '
            'Defaults to the object Label if left empty.',
        )
        add_property(
            obj, 'App::PropertyPath', 'OutputPath',
            'Directory that the URDF file and meshes/ folder are written into.',
        )
        add_property(
            obj, 'App::PropertyPath', 'DefaultMaterialCardPath',
            'FreeCAD material card (.FCMat) used for links that have no '
            'material of their own set.',
        )
        add_property(
            obj, 'App::PropertyMass', 'Mass', 'Sum of all link masses. '
            'Read-only, recomputed by the "Calculate inertia" command.',
            default=fc.Units.Quantity('0 kg'),
        )
        obj.setEditorMode('Mass', 1)  # read-only
        add_property(
            obj, 'App::PropertyString', 'ROSPackage',
            'Name of the ROS package used by the package-relative mesh URI '
            'styles ("package://" and "file://$(find)") - see MeshUriStyle. '
            'Unused when MeshUriStyle is "Relative path".',
            default='',
        )
        # Migration: if ROSPackage already existed on this object before
        # MeshUriStyle did (i.e. MeshUriStyle is being added for the first
        # time here, via init_properties() re-running on an older saved
        # document - see ProxyBase.onDocumentRestored()), preserve prior
        # behavior by defaulting the migrated object to 'package://' instead
        # of the normal 'Relative path' default. New objects (no prior
        # ROSPackage) simply keep the default.
        is_new_mesh_uri_style_property = 'MeshUriStyle' not in obj.PropertiesList
        add_property(
            obj, 'App::PropertyEnumeration', 'MeshUriStyle',
            'Mesh `filename` URI style to use on export: "Relative path" '
            '(unchanged default behavior), "package://<ROSPackage>/..." '
            '(ROS 2-style), or "file://$(find <ROSPackage>)/..." (ROS 1 '
            'roslaunch substitution-arg idiom).',
            default=MESH_URI_STYLES,
        )
        if is_new_mesh_uri_style_property and obj.ROSPackage:
            obj.MeshUriStyle = 'package://'
        add_property(
            obj, 'App::PropertyEnumeration', 'ExportFile',
            'Mesh file format to export. Currently only Collada is '
            'supported; a scaffold for future formats (e.g. STL).',
            default=EXPORT_FILE_FORMATS,
        )
        add_property(
            obj, 'App::PropertyEnumeration', 'ExportTarget',
            'What "Export URDF" writes: "Just URDF + meshes" (default, '
            'unchanged from prior behavior) writes the .urdf file and '
            'meshes/ folder directly into OutputPath; "Full ROS 2 package" '
            'instead creates <OutputPath>/<ROSPackage>/ as a buildable '
            'ament_cmake package, with package.xml, CMakeLists.txt, urdf/, '
            'meshes/, and optionally launch/.',
            default=EXPORT_TARGETS,
        )
        add_property(
            obj, 'App::PropertyBool', 'IncludeRvizLaunch',
            'Only meaningful when ExportTarget is "Full ROS 2 package": also '
            'write launch/rviz.launch.py, starting robot_state_publisher and '
            'joint_state_publisher_gui (no rviz2 node itself).',
            default=False,
        )
        add_property(
            obj, 'App::PropertyBool', 'IncludeGazeboLaunch',
            'Only meaningful when ExportTarget is "Full ROS 2 package": also '
            'write launch/gazebo.launch.py, spawning the robot into modern '
            'Gazebo (ros_gz_sim) via its gz_sim.launch.py and a ros_gz_sim '
            '"create" node, with robot_description supplied by '
            'robot_state_publisher.',
            default=False,
        )

    def get_root_link(self, obj: DocumentObject) -> DocumentObject | None:
        """Return the sole `Link` in `obj.Group` (the base_link), or None if absent.

        `obj.Group` may also hold other, non-kinematic content (collision
        primitives, an organizational `Group`, ...) alongside the base_link;
        that content is ignored here. Raises `ValueError` if `obj.Group`
        contains more than one `Link` — the shape rule (`onChanged` below)
        normally prevents this, but callers should fail loudly rather than
        silently pick one.
        """
        links = [child for child in obj.Group if is_link(child)]
        if not links:
            return None
        if len(links) > 1:
            raise ValueError(
                f'Robot "{obj.Label}" has {len(links)} links directly in its '
                f'Group, expected exactly one (the base_link).',
            )
        return links[0]

    def get_links(self, obj: DocumentObject) -> list[DocumentObject]:
        """Return every `Link` in this robot's kinematic tree, root first.

        Walks depth-first from the root link, following each outgoing joint
        (`link.Group`) to its child link (`joint.Proxy.get_child(joint)`).
        Raises `ValueError` if a link is revisited (a cycle, or a link
        erroneously nested under more than one joint), or if a reachable
        Joint has no child Link (e.g. it was deleted directly, or orphaned
        because an ancestor Link was deleted without cascading — FreeCAD
        does not cascade-delete `Group` children). Returns `[]` if there is
        no root link.
        """
        root = self.get_root_link(obj)
        if root is None:
            return []

        visited: set[int] = set()
        order: list[DocumentObject] = []

        def visit(link: DocumentObject) -> None:
            if id(link) in visited:
                raise ValueError(
                    f'Link "{link.Label}" is reachable more than once in the '
                    f'kinematic tree. Check for a cycle or a link nested '
                    f'under more than one joint.',
                )
            visited.add(id(link))
            order.append(link)
            for joint in link.Group:
                child = joint.Proxy.get_child(joint)
                if child is None:
                    raise ValueError(
                        f'Joint "{joint.Label}" has no child Link (was it '
                        f'deleted?).',
                    )
                visit(child)

        visit(root)
        return order

    def get_joints(self, obj: DocumentObject) -> list[DocumentObject]:
        """Return every `Joint` in this robot's kinematic tree, in visit order."""
        return [joint for link in self.get_links(obj) for joint in link.Group]

    def build_kinematic_tree(
            self, obj: DocumentObject,
    ) -> dict[DocumentObject, list[DocumentObject]]:
        """Return `{link: [child_links]}` built from this robot's nested tree.

        Raises `ValueError` (propagated from `get_links()`) if the tree
        contains a cycle, a link nested under more than one joint, or a
        reachable Joint with no child Link.
        """
        links = self.get_links(obj)
        return {
            link: [joint.Proxy.get_child(joint) for joint in link.Group]
            for link in links
        }

    def onChanged(self, obj: DocumentObject, prop: str) -> None:
        if prop == 'Group' and self.is_execute_ready(obj):
            self._validate_group(obj)
        elif prop == 'ROSPackage' and self.is_execute_ready(obj):
            self._validate_ros_package(obj)

    def _validate_group(self, obj: DocumentObject) -> None:
        """Error unless `obj.Group` contains exactly one `Link` (the base_link).

        Other, non-kinematic content in `Group` (collision primitives, an
        organizational `Group`, ...) is allowed alongside that one Link and
        does not affect this check.
        """
        links = [child for child in obj.Group if is_link(child)]
        if len(links) != 1:
            fc.Console.PrintError(
                f'Robot "{obj.Label}": Group must contain exactly one Link '
                f'(the base_link), found {len(links)}.\n',
            )

    def _validate_ros_package(self, obj: DocumentObject) -> None:
        name = obj.ROSPackage
        if name and not is_valid_ros_package_name(name):
            fc.Console.PrintWarning(
                f'Robot "{obj.Label}": ROSPackage "{name}" is not a valid ROS package name '
                f'(must start with a lowercase letter, then contain only lowercase letters, '
                f'digits, or underscores). It will still be used verbatim if you export using '
                f'a package-relative mesh URI style.\n',
            )


class ViewProviderRobot:
    """View provider (display behavior) for the `Robot` object."""

    def __init__(self, vobj: DocumentObject) -> None:
        vobj.Proxy = self

    def getIcon(self) -> str:
        from ..resources import icon_path
        return icon_path('robot.svg')

    def attach(self, vobj: DocumentObject) -> None:
        self.ViewObject = vobj
        self.Object = vobj.Object

    def __getstate__(self) -> None:
        return None

    def __setstate__(self, state: None) -> None:
        return None


def make_robot(
        doc: DocumentObject,
        name: str = 'Robot',
        base_link_name: str = 'base_link',
) -> DocumentObject:
    """Create and return a new `Robot` object in `doc`, with its base_link."""
    from .link import make_link

    obj = doc.addObject('App::DocumentObjectGroupPython', name)
    Robot(obj)
    link = make_link(doc, base_link_name)
    obj.addObject(link)
    if fc.GuiUp:
        ViewProviderRobot(obj.ViewObject)
    return obj
