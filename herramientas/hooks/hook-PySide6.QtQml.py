"""WebEngine Widgets necesita las bibliotecas QML, no los controles QML externos."""
from PyInstaller.utils.hooks.qt import add_qt6_dependencies

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
