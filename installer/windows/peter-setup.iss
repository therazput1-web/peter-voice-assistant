; Peter 5.0.0 — Windows installer (PETER 6.0 Phase 2, item (h)).
; Built with Inno Setup 6 (6.7.4 verified 2026-12-02).
;
; HOW TO BUILD (see BUILD.md for the full steps):
;   1. On a Windows host:  python installer\windows\build_installer.py
;      (stages the repo into installer\windows\staging\ and runs ISCC
;      automatically when Inno Setup 6 is installed), OR
;   2. Manually, after staging:  ISCC.exe installer\windows\peter-setup.iss
;   Output: Peter-Setup-5.0.0.exe next to the repo root.
;
; WHAT IT INSTALLS:
;   - Peter (the staged repo: main.py, the peter/ package, assets,
;     *.example.json templates, requirements-install.txt, launchers)
;     into {app} (C:\Program Files\Peter by default).
;   - NO personal data: build_installer.py deliberately EXCLUDES
;     my_info_private.json, config.json, knowledge.json, history.json
;     and peter.log from staging. First run creates a fresh local
;     profile via `python main.py setup`.
;   - Python 3.13 is a prerequisite: the installer checks the
;     registry for Python 3.11+ and refuses to continue (offering
;     python.org) when none is found. Python 3.13 is the tested
;     version; 3.11/3.12 also work.
;   - Dependencies are installed AFTER the files land, by
;     install_deps.bat (run as the current user, not admin):
;     pip upgrade, the bundled PyAudio wheel if present (else
;     `pip install PyAudio`, else pipwin), the audioop-lts +
;     standard-aifc backports (needed on Python 3.13), then
;     requirements-install.txt — requirements.txt WITHOUT the
;     webrtcvad line, because webrtcvad needs MSVC build tools and
;     aborts the whole install without them. Peter falls back to
;     RMS loudness detection for voice activity without it.
;   - Shortcuts: Start menu (Peter, Peter — text mode, Peter Setup)
;     and an optional desktop icon. Uninstall via Add/Remove
;     Programs (Inno Setup generates the uninstaller).
;
; NOT YET TESTED ON REAL WINDOWS: the first build in this VM was
; compiled under Wine (see BUILD.md § "Build history"); install it
; on a real Windows machine and run the smoke checklist in
; docs/device-testing.md before calling the installer shipped.

#define MyAppName "Peter"
#define MyAppVersion "5.0.0"
#define MyAppPublisher "The Peter Contributors"
#define MyAppURL "https://github.com/therazput1-web/peter-voice-assistant"

[Setup]
AppId={{8A3F2C1D-4E5B-4A7C-9D2E-1F6A8B3C5D7E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\Peter
DefaultGroupName=Peter
DisableProgramGroupPage=yes
LicenseFile=staging\LICENSE
OutputDir=..\..
OutputBaseFilename=Peter-Setup-{#MyAppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
VersionInfoVersion={#MyAppVersion}
VersionInfoDescription=Peter 5.0.0 — local-first Hindi-first voice assistant
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Staged by installer\windows\build_installer.py (repo minus tests,
; docs, .github, installer, android*, evals, build, website, personal
; data files and caches). The .iss never lists repo files directly,
; so the file list cannot drift from the working copy.
Source: "staging\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\Peter"; Filename: "{app}\peter.bat"; WorkingDir: "{app}"; Comment: "Start Peter (voice mode)"
Name: "{group}\Peter (text mode)"; Filename: "{app}\peter-text.bat"; WorkingDir: "{app}"; Comment: "Start Peter in text mode (no microphone needed)"
Name: "{group}\Peter Setup"; Filename: "{app}\setup.bat"; WorkingDir: "{app}"; Comment: "First-time setup: name, language, city"
Name: "{group}\Uninstall Peter"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Peter"; Filename: "{app}\peter.bat"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\install_deps.bat"; Description: "Install Peter's dependencies (pip — needs internet)"; Flags: postinstall runascurrentuser
Filename: "{app}\setup.bat"; Description: "Run first-time setup (name, language, city)"; Flags: postinstall runascurrentuser skipifsilent

[Code]
var
  PythonPage: TOutputMsgWizardPage;

function PythonInstallKey(const Version: String): String;
begin
  Result := 'SOFTWARE\Python\PythonCore\' + Version + '\InstallPath';
end;

function FindPythonVersion(var FoundVersion: String): Boolean;
var
  Versions: array of String;
  I: Integer;
  Path: String;
begin
  Result := False;
  FoundVersion := '';
  Versions := ['3.13', '3.12', '3.11'];
  for I := 0 to GetArrayLength(Versions) - 1 do
  begin
    { 64-bit view first, then 32-bit view, HKLM then HKCU. }
    if RegQueryStringValue(HKLM64, PythonInstallKey(Versions[I]), '', Path) or
       RegQueryStringValue(HKLM32, PythonInstallKey(Versions[I]), '', Path) or
       RegQueryStringValue(HKCU64, PythonInstallKey(Versions[I]), '', Path) or
       RegQueryStringValue(HKCU32, PythonInstallKey(Versions[I]), '', Path) then
    begin
      if (Path <> '') and FileExists(AddBackslash(Path) + 'python.exe') then
      begin
        FoundVersion := Versions[I];
        Result := True;
        Exit;
      end;
    end;
  end;
end;

function InitializeSetup(): Boolean;
var
  FoundVersion: String;
  Answer: Integer;
begin
  Result := True;
  if FindPythonVersion(FoundVersion) then
  begin
    Log('Found Python ' + FoundVersion + ' in the registry.');
    Exit;
  end;
  { No Python 3.11+ registered. Peter cannot run without it. }
  Answer := MsgBox(
    'Peter needs Python 3.11 or newer (3.13 recommended) to run, but no ' +
    'Python installation was found on this machine.' + #13#10 + #13#10 +
    'Install Python 3.13 from python.org first (tick "Add Python to ' +
    'PATH" during setup), then run this installer again.' + #13#10 +
    #13#10 + 'Click Yes to open the Python download page now, or No ' +
    'to cancel this install.',
    mbConfirmation, MB_YESNO);
  if Answer = IDYES then
    ShellExec('open', 'https://www.python.org/downloads/', '', '', SW_SHOW,
      ewNoWait, 0);
  Result := False;
end;
