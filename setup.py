import os

from setuptools import setup

# 'freecad' is a namespace package (no freecad/__init__.py) so this addon can
# coexist with other freecad.* addons installed under FreeCAD's Mod directory.

version_path = os.path.join(
    os.path.abspath(os.path.dirname(__file__)),
    'freecad', 'freecad2urdf', 'version.py',
)
with open(version_path) as fp:
    exec(fp.read())

setup(
    name='freecad.freecad2urdf',
    version=str(__version__),  # noqa: F821 (defined by the exec() above)
    packages=[
        'freecad',
        'freecad.freecad2urdf',
        'freecad.freecad2urdf.objects',
        'freecad.freecad2urdf.commands',
        'freecad.freecad2urdf.urdf',
        'freecad.freecad2urdf.export',
        'freecad.freecad2urdf.inertia',
        'freecad.freecad2urdf.utils',
    ],
    maintainer='Pablo Vela',
    maintainer_email='pablovela@naver.com',
    url='https://github.com/pvela2017/freecad2urdf',
    description='A FreeCAD workbench to export URDF + Collada meshes from an assembly.',
    install_requires=[],
    include_package_data=True,
)
