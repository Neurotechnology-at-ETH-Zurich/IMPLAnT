#!/bin/sh
# Install IMPLAnT from this unpacked folder.
#   ./install.sh             for you:      ~/.local/opt/IMPLAnT, `implant` in ~/.local/bin
#   sudo ./install.sh --system  for everyone: /opt/IMPLAnT, `implant` in /usr/local/bin
#   ./install.sh --uninstall [--system]
# Settings, logs and downloaded atlases live in ~/.local/share/IMPLAnT and the
# subject database in ~/.implant; uninstalling keeps them.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
SYSTEM=0
UNINSTALL=0
for arg in "$@"; do
    case "$arg" in
        --system) SYSTEM=1 ;;
        --uninstall) UNINSTALL=1 ;;
        *) echo "unknown option: $arg"; exit 2 ;;
    esac
done

if [ "$SYSTEM" = 1 ]; then
    PREFIX=/opt/IMPLAnT; BIN=/usr/local/bin; APPS=/usr/share/applications; ICONS=/usr/share/icons/hicolor/256x256/apps
else
    PREFIX="$HOME/.local/opt/IMPLAnT"; BIN="$HOME/.local/bin"; APPS="$HOME/.local/share/applications"; ICONS="$HOME/.local/share/icons/hicolor/256x256/apps"
fi

if [ "$UNINSTALL" = 1 ]; then
    rm -rf "$PREFIX"
    rm -f "$BIN/implant" "$APPS/implant.desktop" "$ICONS/implant.png"
    echo "IMPLAnT removed from $PREFIX."
    exit 0
fi

mkdir -p "$PREFIX" "$BIN" "$APPS" "$ICONS"
rm -rf "$PREFIX"
cp -a "$HERE/IMPLAnT" "$PREFIX"
ln -sf "$PREFIX/IMPLAnT" "$BIN/implant"
cp "$HERE/implant.png" "$ICONS/implant.png"
sed "s|@EXEC@|$PREFIX/IMPLAnT|" "$HERE/implant.desktop" > "$APPS/implant.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" >/dev/null 2>&1 || true

echo "IMPLAnT installed in $PREFIX."
echo "Start it from your applications menu or with: implant"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "(add $BIN to your PATH to use the implant command)";; esac
