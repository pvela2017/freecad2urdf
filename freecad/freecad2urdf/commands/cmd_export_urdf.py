"""Command: export the selected Robot to URDF + Collada meshes, or a full ROS 2 package."""

from __future__ import annotations

import FreeCAD as fc
import FreeCADGui as fcgui

from ..export.ros_package_exporter import export_ros_package
from ..export.urdf_exporter import ExportError, export_robot
from ..resources import icon_path
from ..urdf.ros_package import MESH_URI_STYLES
from ..urdf.ros_package_files import EXPORT_TARGETS
from ._selection import report_error, selected_robot

_PACKAGE_RELATIVE_STYLES = ('package://', 'file://$(find)')


def _choose_output_directory(initial: str) -> str:
    from PySide import QtGui  # PySide's QtWidgets are re-exported under QtGui in FreeCAD's shim
    return QtGui.QFileDialog.getExistingDirectory(
        fcgui.getMainWindow(), 'Export URDF: choose an output directory', initial,
    )


def _prompt_export_options(robot) -> bool:
    """Prompt for mesh URI style, ROS package name, and ROS 2 package export options.

    Covers `Robot.MeshUriStyle`/`Robot.ROSPackage` (mesh URI style group) and
    `Robot.ExportTarget`/`Robot.IncludeRvizLaunch`/`Robot.IncludeGazeboLaunch`
    (full ROS 2 package export group) - two fully independent control groups
    in the same dialog, writing all five properties back on OK. Shown
    unconditionally on every export. Returns True (and updates `robot`) if
    the user accepted the dialog, False (leaving `robot` untouched) if they
    cancelled it.
    """
    from PySide import QtGui  # PySide's QtWidgets are re-exported under QtGui in FreeCAD's shim

    dialog = QtGui.QDialog(fcgui.getMainWindow())
    dialog.setWindowTitle('Export URDF: options')
    layout = QtGui.QVBoxLayout(dialog)

    mesh_uri_group_box = QtGui.QGroupBox('Mesh URI style', dialog)
    mesh_uri_layout = QtGui.QVBoxLayout(mesh_uri_group_box)

    button_group = QtGui.QButtonGroup(dialog)
    radio_buttons = {}
    for style in MESH_URI_STYLES:
        radio = QtGui.QRadioButton(style, mesh_uri_group_box)
        if style == robot.MeshUriStyle:
            radio.setChecked(True)
        button_group.addButton(radio)
        radio_buttons[style] = radio
        mesh_uri_layout.addWidget(radio)

    package_edit = QtGui.QLineEdit(robot.ROSPackage, mesh_uri_group_box)
    mesh_uri_layout.addWidget(QtGui.QLabel('ROS package name:', mesh_uri_group_box))
    mesh_uri_layout.addWidget(package_edit)
    layout.addWidget(mesh_uri_group_box)

    export_target_group_box = QtGui.QGroupBox('ROS 2 package export', dialog)
    export_target_layout = QtGui.QVBoxLayout(export_target_group_box)

    export_target_button_group = QtGui.QButtonGroup(dialog)
    export_target_radio_buttons = {}
    for target in EXPORT_TARGETS:
        radio = QtGui.QRadioButton(target, export_target_group_box)
        if target == robot.ExportTarget:
            radio.setChecked(True)
        export_target_button_group.addButton(radio)
        export_target_radio_buttons[target] = radio
        export_target_layout.addWidget(radio)

    rviz_checkbox = QtGui.QCheckBox('Include RViz launch', export_target_group_box)
    rviz_checkbox.setChecked(bool(robot.IncludeRvizLaunch))
    export_target_layout.addWidget(rviz_checkbox)

    gazebo_checkbox = QtGui.QCheckBox('Include Gazebo launch', export_target_group_box)
    gazebo_checkbox.setChecked(bool(robot.IncludeGazeboLaunch))
    export_target_layout.addWidget(gazebo_checkbox)

    layout.addWidget(export_target_group_box)

    button_box = QtGui.QDialogButtonBox(
        QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel, dialog,
    )
    layout.addWidget(button_box)

    def selected_style() -> str:
        for style, radio in radio_buttons.items():
            if radio.isChecked():
                return style
        return MESH_URI_STYLES[0]

    def selected_export_target() -> str:
        for target, radio in export_target_radio_buttons.items():
            if radio.isChecked():
                return target
        return EXPORT_TARGETS[0]

    def update_state() -> None:
        style = selected_style()
        needs_package_for_mesh_uri = style in _PACKAGE_RELATIVE_STYLES
        package_edit.setEnabled(needs_package_for_mesh_uri)

        wants_full_package = selected_export_target() == EXPORT_TARGETS[1]
        rviz_checkbox.setEnabled(wants_full_package)
        gazebo_checkbox.setEnabled(wants_full_package)

        needs_package = needs_package_for_mesh_uri or wants_full_package
        ok_button = button_box.button(QtGui.QDialogButtonBox.Ok)
        ok_button.setEnabled(not (needs_package and not package_edit.text().strip()))

    for radio in radio_buttons.values():
        radio.toggled.connect(update_state)
    for radio in export_target_radio_buttons.values():
        radio.toggled.connect(update_state)
    package_edit.textChanged.connect(update_state)
    update_state()

    button_box.accepted.connect(dialog.accept)
    button_box.rejected.connect(dialog.reject)

    if dialog.exec_() != QtGui.QDialog.Accepted:
        return False

    robot.MeshUriStyle = selected_style()
    robot.ROSPackage = package_edit.text().strip()
    robot.ExportTarget = selected_export_target()
    robot.IncludeRvizLaunch = rviz_checkbox.isChecked()
    robot.IncludeGazeboLaunch = gazebo_checkbox.isChecked()
    return True


class ExportUrdfCommand:
    """Export the selected Robot to URDF + Collada meshes, or a full ROS 2 package.

    Writes `<OutputPath>/<robot_name>.urdf` + `<OutputPath>/meshes/*.dae`
    when `Robot.ExportTarget` is "Just URDF + meshes" (the default), or a
    complete buildable `<OutputPath>/<ROSPackage>/` ament_cmake package
    (package.xml, CMakeLists.txt, urdf/, meshes/, optionally launch/) when
    it's "Full ROS 2 package". Prompts for `Robot.OutputPath` with a
    directory picker if it isn't already set.
    """

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('export.svg'),
            'MenuText': 'Export URDF',
            'ToolTip': 'Export the selected Robot to URDF/meshes, or a full ROS 2 package.',
        }

    def IsActive(self) -> bool:
        return fc.ActiveDocument is not None

    def Activated(self) -> None:
        robot = selected_robot()
        if robot is None:
            report_error('Export URDF: select a Robot.')
            return

        output_path = robot.OutputPath
        if not output_path:
            output_path = _choose_output_directory(fc.ActiveDocument.FileName or '')
            if not output_path:
                return  # user cancelled the directory picker
            robot.OutputPath = output_path

        if not _prompt_export_options(robot):
            return  # user cancelled the export options dialog

        try:
            if robot.ExportTarget == EXPORT_TARGETS[1]:  # 'Full ROS 2 package'
                package_root = export_ros_package(robot, output_path)
                fc.Console.PrintMessage(f'Export URDF: wrote ROS 2 package to "{package_root}".\n')
            else:
                urdf_path = export_robot(robot, output_path)
                fc.Console.PrintMessage(f'Export URDF: wrote "{urdf_path}".\n')
        except ExportError as exc:
            for error in exc.errors:
                report_error(f'Export URDF: {error}')
            return


fcgui.addCommand('Freecad2Urdf_ExportUrdf', ExportUrdfCommand())
