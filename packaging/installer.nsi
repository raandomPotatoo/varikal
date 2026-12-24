; Installs for the current user only, so no administrator password is needed.
Unicode true
SetCompressor /SOLID lzma
!include MUI2.nsh
!include FileFunc.nsh

Name "Varikal"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\Varikal"
InstallDirRegKey HKCU "Software\Varikal" "Folder"
RequestExecutionLevel user
BrandingText "Varikal ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey ProductName "Varikal"
VIAddVersionKey FileDescription "Varikal Setup"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey LegalCopyright ""

!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\Varikal"
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_WELCOMEPAGE_TEXT "This puts Varikal on your computer. Python and everything else it needs is included.$\r$\n$\r$\nThe tools that listen to singing are larger and depend on your graphics card. Varikal offers to download them the first time you need them, and then needs about 10 GB of free space."
!define MUI_FINISHPAGE_RUN "$INSTDIR\runtime\Varikal.exe"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "This removes the app and its speech tools. Your projects, recordings and videos are kept."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Windows keeps a running program's files locked, so a file that cannot be opened means the app is open.
!macro NotRunning un
Function ${un}NotRunning
  again:
  IfFileExists "$INSTDIR\runtime\Varikal.exe" 0 fine
  ClearErrors
  FileOpen $0 "$INSTDIR\runtime\Varikal.exe" a
  IfErrors 0 close
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Varikal is open. Close it, then try again." /SD IDCANCEL IDRETRY again
  Abort
  close:
  FileClose $0
  fine:
FunctionEnd
!macroend
!insertmacro NotRunning ""
!insertmacro NotRunning "un."

Section
  Call NotRunning
  SetOutPath "$INSTDIR\runtime"
  ; Clear out the previous version. Downloaded speech tools live beside these and stay.
  !include "${OLD}"
  File /r "${APP}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  SetOutPath "$INSTDIR\runtime"
  CreateShortcut "$SMPROGRAMS\Varikal.lnk" "$INSTDIR\runtime\Varikal.exe"
  CreateShortcut "$DESKTOP\Varikal.lnk" "$INSTDIR\runtime\Varikal.exe"

  WriteRegStr HKCU "Software\Varikal" "Folder" "$INSTDIR"
  WriteRegStr HKCU "Software\Classes\.varikal" "" "Varikal.Project"
  WriteRegStr HKCU "Software\Classes\Varikal.Project" "" "Varikal project"
  WriteRegStr HKCU "Software\Classes\Varikal.Project\DefaultIcon" "" "$INSTDIR\runtime\Varikal.exe,0"
  WriteRegStr HKCU "Software\Classes\Varikal.Project\shell\open\command" "" '"$INSTDIR\runtime\Varikal.exe" "%1"'
  WriteRegStr HKCU "${UNINST}" "DisplayName" "Varikal"
  WriteRegStr HKCU "${UNINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST}" "DisplayIcon" "$INSTDIR\runtime\Varikal.exe"
  WriteRegStr HKCU "${UNINST}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINST}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST}" "NoRepair" 1
  ${GetSize} "$INSTDIR\runtime" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINST}" "EstimatedSize" $0
SectionEnd

Section "Uninstall"
  Call un.NotRunning
  ; Only the folder this installer made is removed, never one the user picked.
  IfFileExists "$INSTDIR\runtime\python312.dll" 0 +2
    RMDir /r "$INSTDIR\runtime"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Varikal.lnk"
  Delete "$DESKTOP\Varikal.lnk"
  DeleteRegKey HKCU "Software\Classes\.varikal"
  DeleteRegKey HKCU "Software\Classes\Varikal.Project"
  DeleteRegKey HKCU "Software\Varikal"
  DeleteRegKey HKCU "${UNINST}"
SectionEnd
