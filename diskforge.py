#!/usr/bin/env python3
"""DiskForge – virtuální mechanika a vypalování disků pro Linux."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from diskforge_app.i18n import tr  # noqa: E402


def parse(argv):
    p = argparse.ArgumentParser(prog="diskforge", description=tr('DiskForge – virtuální mechanika a vypalování disků'))
    p.add_argument("files", nargs="*", metavar="OBRAZ", help=tr('obrazy disků k připojení'))
    p.add_argument("--mount", nargs="+", metavar="OBRAZ", help=tr('připojit obrazy disků'))
    p.add_argument("--unmount-all", action="store_true", help=tr('odpojit všechny obrazy'))
    p.add_argument("--burn", metavar="OBRAZ", help=tr('otevřít vypalování s daným obrazem'))
    p.add_argument("--burn-page", action="store_true", help=tr('otevřít stránku vypalování'))
    p.add_argument("--rip", action="store_true", help=tr('otevřít vytvoření obrazu z disku'))
    p.add_argument("--iso-from-folder", metavar="SLOŽKA", help=tr('vytvořit ISO ze složky'))
    p.add_argument("--checksum", metavar="OBRAZ", help=tr('spočítat kontrolní součet obrazu'))
    p.add_argument("--tray", action="store_true", help=tr('spustit skrytě v systémové liště'))
    p.add_argument("--version", action="store_true")
    a = p.parse_args(argv)
    paths = [os.path.abspath(x) for x in (a.files or []) + (a.mount or [])]
    return {"mount": paths, "unmount_all": a.unmount_all,
            "burn": os.path.abspath(a.burn) if a.burn else "", "burn_page": a.burn_page, "rip": a.rip,
            "iso_folder": os.path.abspath(a.iso_from_folder) if a.iso_from_folder else "",
            "checksum": os.path.abspath(a.checksum) if a.checksum else "",
            "tray_only": a.tray, "version": a.version}


DEPS = {
    "fedora": "dnf install -y python3-pyqt6 qt6-qtsvg",
    "debian": "apt-get update && apt-get install -y python3-pyqt6 python3-pyqt6.qtsvg",
    "arch": "pacman -S --needed --noconfirm python-pyqt6 qt6-svg",
}


def _missing():
    try:
        import PyQt6.QtWidgets, PyQt6.QtSvg, PyQt6.QtNetwork  # noqa: F401
    except ImportError:
        return ["PyQt6"]
    return []


def ensure_deps():
    """Při spuštění ze zdrojáků doinstaluje PyQt6 a program restartuje."""
    import shutil
    import subprocess
    missing = _missing()
    if not missing:
        return True
    if sys.platform == "win32":
        return False
    if os.environ.get("DISKFORGE_DEPS_TRIED"):
        return False
    from diskforge_app.procs import distro_family
    cmd = DEPS.get(distro_family())
    print(tr('DiskForge doinstalovává potřebné součásti (PyQt6)…'))
    ok = False
    if cmd and shutil.which("pkexec"):
        ok = subprocess.call(["pkexec", "/bin/sh", "-c", cmd]) == 0
    if not ok or _missing():
        subprocess.call([sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "PyQt6"])
    os.environ["DISKFORGE_DEPS_TRIED"] = "1"
    os.execv(sys.executable, [sys.executable] + sys.argv)


def main():
    args = parse(sys.argv[1:])
    if args["version"]:
        from diskforge_app.config import VERSION
        print(VERSION)
        return 0
    if not ensure_deps():
        print(tr('Chybí PyQt6 – nainstalujte balíček python3-pyqt6.'))
        return 1

    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from PyQt6.QtWidgets import QApplication

    import getpass
    name = "diskforge-" + (str(os.getuid()) if hasattr(os, "getuid") else getpass.getuser())
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(400):
        sock.write(json.dumps(sys.argv[1:]).encode())
        sock.flush()
        sock.waitForBytesWritten(1000)
        sock.disconnectFromServer()
        return 0

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("DiskForge")
    app.setDesktopFileName("diskforge")
    app.setQuitOnLastWindowClosed(False)
    from diskforge_app import i18n
    from PyQt6.QtCore import QLibraryInfo, QTranslator
    if i18n.LANG == "cs":
        qt_tr = QTranslator(app)
        if qt_tr.load("qtbase_cs", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(qt_tr)

    from diskforge_app.config import cfg
    from diskforge_app.ui import theme
    theme.set_theme(cfg().get("theme"))
    app.setStyleSheet(theme.stylesheet())
    f = QFont()
    f.setPointSizeF(10)
    app.setFont(f)

    from diskforge_app.ui.core import Core
    from diskforge_app.ui.main_window import MainWindow
    core = Core()
    win = MainWindow(core, start_hidden=args["tray_only"])
    server = QLocalServer()
    QLocalServer.removeServer(name)
    server.listen(name)

    def incoming():
        c = server.nextPendingConnection()

        def read():
            try:
                win.handle_args(parse(json.loads(bytes(c.readAll()).decode() or "[]")))
            except (ValueError, SystemExit):
                win.bring_up()
        c.readyRead.connect(read)
    server.newConnection.connect(incoming)
    win.handle_args(args)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
