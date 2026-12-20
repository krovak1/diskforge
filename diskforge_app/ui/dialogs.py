"""Jednoduché dialogy ve stylu aplikace."""
from PyQt6.QtWidgets import QMessageBox

from ..i18n import tr


def confirm(parent, title, text, ok_text=None, danger=False):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(f"<b>{title}</b>")
    box.setInformativeText(text)
    box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
    ok = box.addButton(ok_text or tr('Pokračovat'), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr('Zrušit'), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(ok)
    box.exec()
    return box.clickedButton() is ok


def info(parent, title, text, kind="info"):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(f"<b>{title}</b>")
    box.setInformativeText(text)
    box.setIcon({"info": QMessageBox.Icon.Information, "warn": QMessageBox.Icon.Warning,
                 "danger": QMessageBox.Icon.Critical}.get(kind, QMessageBox.Icon.Information))
    box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
    box.exec()
