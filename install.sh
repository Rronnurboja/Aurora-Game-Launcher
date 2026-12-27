#!/usr/bin/env bash
set -euo pipefail

# Public repos must never prompt for credentials. Fail clearly instead.
export GIT_TERMINAL_PROMPT=0

APP_ID="io.github.Rronnurboja.Aurora-Game-Launcher"
REPO_URL="${AURORA_REPO_URL:-https://github.com/Rronnurboja/Aurora-Game-Launcher.git}"
BRANCH="${AURORA_BRANCH:-main}"
INSTALL_DIR="${AURORA_INSTALL_DIR:-$HOME/.local/share/aurora-game-launcher}"
BIN_DIR="${AURORA_BIN_DIR:-$HOME/.local/bin}"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
META_DIR="$HOME/.local/share/metainfo"

have() { command -v "$1" >/dev/null 2>&1; }

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m==>\033[0m %s\n' "$*" >&2; }
err()  { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

have python3 || err "python3 is required."
have git || err "git is required."

# Find a Python interpreter that can actually import GTK 4 + libadwaita.
# A virtualenv/conda/pyenv Python often shadows the system interpreter and
# cannot see the system GI typelibs, which caused false "missing" errors.
check_gtk() {
  "$1" - <<'PY' >/dev/null 2>&1
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw
PY
}

PYTHON=""
for candidate in "${PYTHON:-}" python3 /usr/bin/python3 /usr/local/bin/python3; do
  [ -n "$candidate" ] || continue
  command -v "$candidate" >/dev/null 2>&1 || continue
  if check_gtk "$candidate"; then
    PYTHON="$(command -v "$candidate")"
    break
  fi
done

if [ -z "$PYTHON" ]; then
  warn "GTK4/libadwaita Python bindings were not found."
  warn "Exact error from 'python3':"
  python3 - <<'PY' 2>&1 | sed 's/^/  /' || true
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw
PY
  warn "Install the system packages (or deactivate your virtualenv), then rerun:"
  warn "  Arch/CachyOS: sudo pacman -S python python-gobject gtk4 libadwaita python-pillow python-requests git curl"
  warn "  Debian/Ubuntu: sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-pil python3-requests git curl"
  warn "  Fedora: sudo dnf install python3 python3-gobject gtk4 libadwaita python3-pillow python3-requests git curl"
  err "Missing system GTK dependencies."
fi

info "Using Python: $PYTHON"

# Install Python deps for the selected interpreter when missing.
if ! "$PYTHON" - <<'PY' >/dev/null 2>&1
import PIL, requests
PY
then
  info "Installing Pillow and requests..."
  "$PYTHON" -m pip install --user --upgrade requests Pillow
fi

mkdir -p "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR" "$META_DIR" "$(dirname "$INSTALL_DIR")"

if [ -d "$INSTALL_DIR/.git" ]; then
  info "Updating existing install..."
  git -C "$INSTALL_DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$INSTALL_DIR" checkout "$BRANCH" >/dev/null 2>&1 || true
  git -C "$INSTALL_DIR" reset --hard "origin/$BRANCH"
else
  info "Downloading Aurora Game Launcher..."
  rm -rf "$INSTALL_DIR"
  if ! git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR"; then
    err "Could not download from $REPO_URL. Check that the repo exists, is public, and the name is correct."
  fi
fi

info "Installing launcher..."
cat > "$BIN_DIR/aurora-launcher" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="$INSTALL_DIR\${PYTHONPATH:+:\${PYTHONPATH}}"
exec "$PYTHON" -m aurora_launcher.main "\$@"
EOF
chmod +x "$BIN_DIR/aurora-launcher"
# Friendly alias
ln -sf "$BIN_DIR/aurora-launcher" "$BIN_DIR/aurora"

install -Dm644 "$INSTALL_DIR/data/$APP_ID.desktop" "$DESKTOP_DIR/$APP_ID.desktop"
install -Dm644 "$INSTALL_DIR/data/$APP_ID.metainfo.xml" "$META_DIR/$APP_ID.metainfo.xml"
install -Dm644 "$INSTALL_DIR/data/aurora-launcher.svg" "$ICON_DIR/$APP_ID.svg"
install -Dm644 "$INSTALL_DIR/data/aurora-launcher.png" "$HOME/.local/share/icons/hicolor/256x256/apps/$APP_ID.png"

if have update-desktop-database; then
  update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi
if have gtk4-update-icon-cache; then
  gtk4-update-icon-cache -q "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

info "Installed Aurora Game Launcher."
echo "Run: aurora-launcher (or: aurora)"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) warn "$BIN_DIR is not in PATH. Add this to your shell profile:"; echo "  export PATH=\"$BIN_DIR:\$PATH\"" ;;
esac
