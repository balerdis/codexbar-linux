#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="$HOME/.local/share/codexbar-linux"
BIN_DIR="$HOME/.local/bin"
VENV_DIR="$INSTALL_DIR/venv"

echo "=== CodexBar Linux Installer ==="

# Verify codexbar CLI is available
if ! command -v codexbar >/dev/null 2>&1; then
  echo "ERROR: codexbar CLI not found in PATH."
  echo "Please install it first: brew install steipete/tap/codexbar"
  exit 1
fi

echo "Found codexbar at: $(which codexbar)"

# Create directories
mkdir -p "$INSTALL_DIR"
mkdir -p "$BIN_DIR"

# Install source
echo "Installing source to $INSTALL_DIR..."
rsync -a --delete "$SCRIPT_DIR/codexbar_linux/" "$INSTALL_DIR/codexbar_linux/"
rsync -a --delete "$SCRIPT_DIR/assets/" "$INSTALL_DIR/assets/"
cp "$SCRIPT_DIR/requirements.txt" "$INSTALL_DIR/"

# Create virtualenv with system site packages so gi/Notify are available
echo "Creating Python virtualenv (with system site packages)..."
python3 -m venv "$VENV_DIR" --system-site-packages
source "$VENV_DIR/bin/activate"

# Upgrade pip
pip install --upgrade pip wheel

# Install pure-Python dependencies only (gi/Notify come from system)
echo "Installing Python dependencies..."
if [[ -s "$INSTALL_DIR/requirements.txt" ]]; then
  pip install -r "$INSTALL_DIR/requirements.txt"
fi

# Create launcher script
cat > "$BIN_DIR/codexbar-linux" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
VENV_DIR="$HOME/.local/share/codexbar-linux/venv"
INSTALL_DIR="$HOME/.local/share/codexbar-linux"
COMPAT_DIR="$HOME/.local/lib/codexbar-compat"
export LD_LIBRARY_PATH="${COMPAT_DIR}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONPATH="${INSTALL_DIR}:${PYTHONPATH:-}"
exec "$VENV_DIR/bin/python" -m codexbar_linux "$@"
EOF
chmod +x "$BIN_DIR/codexbar-linux"

# Create .desktop entry for application menu
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/codexbar-linux.desktop" <<EOF
[Desktop Entry]
Name=CodexBar Linux
Comment=AI coding provider usage monitor
Exec=$BIN_DIR/codexbar-linux
Icon=$INSTALL_DIR/assets/icon.svg
Type=Application
Categories=Utility;Development;
Terminal=false
EOF

# Autostart entry
mkdir -p "$HOME/.config/autostart"
cp "$HOME/.local/share/applications/codexbar-linux.desktop" "$HOME/.config/autostart/codexbar-linux.desktop"

echo ""
echo "✅ Installation complete!"
echo "   Binary: $BIN_DIR/codexbar-linux"
echo "   Source: $INSTALL_DIR"
echo ""
echo "Run now:    codexbar-linux"
echo "Autostart:  enabled (~/.config/autostart/)"
echo ""
echo "To uninstall, run:"
echo "  rm -rf $INSTALL_DIR $BIN_DIR/codexbar-linux"
echo "  rm ~/.config/autostart/codexbar-linux.desktop ~/.local/share/applications/codexbar-linux.desktop"
