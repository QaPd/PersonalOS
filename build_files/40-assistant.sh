#!/usr/bin/env bash
#
# Peanut, the PeanutOS assistant (Claude Code under the hood), and the official Claude app helper.
#
#   /usr/share/peanutos/peanut/    the app: window (peanut.py), engine, PeanutOS tools (MCP), interface
#   /usr/bin/peanut                starts it; Meta+C (or the Copilot key) opens it (kglobalaccel)
#   /usr/bin/peanutos-claude-app   installs Anthropic's Claude app into the home folder and keeps it updated
#
# Claude Code and the Claude app are downloaded from Anthropic on the user's PC, not baked into the image.

set -xeuo pipefail

chmod 0755 /usr/bin/peanut /usr/bin/peanutos-claude-app /usr/libexec/peanutos-kvm-access

# Everything Peanut's window and tools need must be here, or the build stops.
python3 - <<'PY'
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, WebKit2, GdkPixbuf  # noqa: F401
import tarfile
assert hasattr(tarfile, "data_filter"), "Python needs tarfile.data_filter"
print("Peanut's Python, GTK and WebKit are present")
PY
for script in /usr/share/peanutos/peanut/peanut.py /usr/share/peanutos/peanut/peanut_core.py \
    /usr/share/peanutos/peanut/peanut_mcp.py /usr/share/peanutos/peanut/peanut_computer.py /usr/bin/peanutos-claude-app; do
    python3 -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' "${script}"
done
for tool in spectacle skopeo gpg gpgv pkexec konsole; do
    command -v "${tool}" || echo "::warning title=Peanut::${tool} is missing; some Peanut features won't work."
done

# Check for a new Claude app every day, for accounts that installed it.
systemctl --global enable peanutos-claude-app-update.timer

gtk-update-icon-cache -f /usr/share/icons/hicolor || true
