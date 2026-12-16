"""
Graphical interface for the ZPyDosi scripts (walkthroughs A and B of TUTORIAL.md).

Start it with ``zpydosi-gui [workspace]`` or ``python -m ZPyDosi.gui [workspace]``.
The modules ``sheets``, ``steps``, ``runner`` and ``workspace`` do not need tkinter.
"""


def main(argv=None):
    from .app import main as _main
    _main(argv)
