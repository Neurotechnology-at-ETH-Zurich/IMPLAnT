IMPLAnT
=======

macOS
  Drag IMPLAnT into Applications. The app is not signed with an Apple
  Developer ID, so the first time: right-click IMPLAnT > Open > Open.
  If macOS says the app is damaged, run once in Terminal:
      xattr -cr /Applications/IMPLAnT.app

Windows
  Run the setup program. It installs for your user only (no administrator
  rights needed); administrators can choose an all-users install. Windows
  SmartScreen may warn about an unknown publisher: More info > Run anyway.

Linux (x86-64, glibc 2.35 or newer, e.g. Ubuntu 22.04+)
  tar xzf IMPLAnT-*-linux-x86_64.tar.gz && cd IMPLAnT-*-linux-x86_64
  ./install.sh                 (for you)    or    sudo ./install.sh --system
  Needs the usual desktop OpenGL/X11 libraries (on Ubuntu:
  sudo apt install libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 libpulse0).

Where IMPLAnT keeps your files
  Settings, logs, recent sessions and downloaded atlases:
    macOS    ~/Library/Application Support/IMPLAnT
    Windows  %LOCALAPPDATA%\IMPLAnT
    Linux    ~/.local/share/IMPLAnT
  Subject database: ~/.implant/implant.db
  These stay when you update or uninstall IMPLAnT.

Checking an installation
  Run IMPLAnT with --self-test to check its libraries and bundled tools:
    macOS    /Applications/IMPLAnT.app/Contents/MacOS/IMPLAnT --self-test
    Windows  "%LOCALAPPDATA%\Programs\IMPLAnT\IMPLAnT.exe" --self-test report.txt
    Linux    implant --self-test

Atlases are downloaded on first use. ANTs (registration) is included.
