"""UI balíček a kompatibilní importy pro různé verze PyQt6."""
from PyQt6 import QtWidgets as _QtWidgets

if not hasattr(_QtWidgets, "QFileSystemModel"):
    from PyQt6.QtGui import QFileSystemModel as _QFileSystemModel
    _QtWidgets.QFileSystemModel = _QFileSystemModel
