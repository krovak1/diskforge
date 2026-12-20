; NSIS – instalátor DiskForge pro Windows. Spuštění: makensis /DVERSION=2.0.1 installer.nsi
Unicode true
!include "MUI2.nsh"
!ifndef VERSION
  !define VERSION "0.0.0"
!endif
Name "DiskForge"
OutFile "..\..\dist\DiskForge-${VERSION}-setup.exe"
InstallDir "$PROGRAMFILES64\DiskForge"
InstallDirRegKey HKLM "Software\DiskForge" "Dir"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
!define MUI_ICON "diskforge.ico"
!define MUI_UNICON "diskforge.ico"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\DiskForge.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Czech"
!insertmacro MUI_LANGUAGE "English"

Section "DiskForge"
  SetOutPath "$INSTDIR"
  File /r "..\..\dist\DiskForge\*.*"
  File "diskforge.ico"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateDirectory "$SMPROGRAMS\DiskForge"
  CreateShortcut "$SMPROGRAMS\DiskForge\DiskForge.lnk" "$INSTDIR\DiskForge.exe" "" "$INSTDIR\diskforge.ico"
  CreateShortcut "$DESKTOP\DiskForge.lnk" "$INSTDIR\DiskForge.exe" "" "$INSTDIR\diskforge.ico"
  ; Kontextová nabídka: ISO / IMG / BIN / CUE / MDF / NRG
  !macro ASSOC EXT
    WriteRegStr HKCR "SystemFileAssociations\.${EXT}\shell\DiskForgeBurn" "" "Vypálit pomocí DiskForge"
    WriteRegStr HKCR "SystemFileAssociations\.${EXT}\shell\DiskForgeBurn" "Icon" "$INSTDIR\diskforge.ico"
    WriteRegStr HKCR "SystemFileAssociations\.${EXT}\shell\DiskForgeBurn\command" "" '"$INSTDIR\DiskForge.exe" --burn "%1"'
  !macroend
  !insertmacro ASSOC "iso"
  !insertmacro ASSOC "img"
  !insertmacro ASSOC "cue"
  !insertmacro ASSOC "mdf"
  !insertmacro ASSOC "nrg"
  WriteRegStr HKCR "Directory\shell\DiskForgeIso" "" "Vytvořit ISO pomocí DiskForge"
  WriteRegStr HKCR "Directory\shell\DiskForgeIso" "Icon" "$INSTDIR\diskforge.ico"
  WriteRegStr HKCR "Directory\shell\DiskForgeIso\command" "" '"$INSTDIR\DiskForge.exe" --iso-from-folder "%1"'
  WriteRegStr HKLM "Software\DiskForge" "Dir" "$INSTDIR"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\DiskForge" "DisplayName" "DiskForge"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\DiskForge" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\DiskForge" "DisplayIcon" "$INSTDIR\diskforge.ico"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\DiskForge" "UninstallString" '"$INSTDIR\uninstall.exe"'
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\DiskForge\DiskForge.lnk"
  RMDir "$SMPROGRAMS\DiskForge"
  Delete "$DESKTOP\DiskForge.lnk"
  !macro UNASSOC EXT
    DeleteRegKey HKCR "SystemFileAssociations\.${EXT}\shell\DiskForgeBurn"
  !macroend
  !insertmacro UNASSOC "iso"
  !insertmacro UNASSOC "img"
  !insertmacro UNASSOC "cue"
  !insertmacro UNASSOC "mdf"
  !insertmacro UNASSOC "nrg"
  DeleteRegKey HKCR "Directory\shell\DiskForgeIso"
  DeleteRegKey HKLM "Software\DiskForge"
  DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\DiskForge"
  RMDir /r "$INSTDIR"
SectionEnd
