; Peter 4.0 — one-click Windows installer (Phase 1, F1.6).
; Built with Inno Setup 6 (https://jrsoftware.org/isinfo.php).
; Run: python installer/windows/build_installer.py
;
; What it installs:
;   - Peter (the repo, minus tests/docs) into {app}
;   - Python 3.12 is a prerequisite (the installer checks for it and
;     points at python.org if it is missing)
;   - pip install -r requirements.txt, SKIPPING webrtcvad (needs MSVC
;     build tools and the PyAudio wheel path below covers audio; Peter
;     falls back to RMS loudness detection without it)
;   - The PyAudio wheel bundled in vendor/ (see build_installer.py)
;     because pipwin.exe is blocked by Device Guard on some machines.
;
; Nothing is downloaded at install time except what pip needs; the
; installer never touches the user's profile (~/.peter is created on
; first run by `python main.py setup`).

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
DefaultDirName={autopf}\Peter
DefaultGroupName=Peter
OutputDir=..\..
OutputBaseFilename=Peter-Setup-{#MyAppVersion}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Files]
Source: "staging\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\Peter"; Filename: "{app}\peter.bat"
Name: "{group}\Peter Setup"; Filename: "{app}\setup.bat"

[Run]
Filename: "{app}\install_deps.bat"; Description: "Install Peter's dependencies (pip)"; Flags: postinstall runascurrentuser
Filename: "{app}\setup.bat"; Description: "Run first-time setup (name, language, city)"; Flags: postinstall runascurrentuser skipifsilent
