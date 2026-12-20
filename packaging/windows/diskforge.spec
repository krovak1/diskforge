# PyInstaller – DiskForge pro Windows (spouští se z kořene repozitáře)
import os
root = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
tools = os.path.join(root, "build", "tools")
datas = [(os.path.join(root, "data", "diskforge.svg"), "data")]
if os.path.isdir(tools):
    datas.append((tools, "tools"))

a = Analysis([os.path.join(root, "diskforge.py")], pathex=[root], datas=datas,
             hiddenimports=["pycdlib", "PyQt6.QtSvg"], excludes=["tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="DiskForge", console=False,
          icon=os.path.join(SPECPATH, "diskforge.ico"), uac_admin=False)
coll = COLLECT(exe, a.binaries, a.datas, name="DiskForge")
