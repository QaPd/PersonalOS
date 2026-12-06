#!/usr/bin/env bash
#
# Apps PeanutOS adds on top of Bazzite.
#
#   Roblox (Sober) and Roblox Studio (Vinegar), both unofficial apps by VinegarHQ from Flathub.
#     /usr/share/peanutos/flatpaks              the list
#     peanutos-flatpaks.service                 installs it at startup, for everyone, once per app
#     /usr/libexec/peanutos-pin-apps            pins Studio and Roblox to each account's taskbar
#     /usr/bin/peanutos-roblox-studio-mcp       Roblox Studio's MCP server for Peanut and Claude Code
#
# Flatpaks live in /var, so they're downloaded on the PC, not baked into the image.

set -xeuo pipefail

SCRIPTS=(/usr/libexec/peanutos-flatpaks /usr/libexec/peanutos-pin-apps /usr/bin/peanutos-roblox-studio-mcp)
chmod 0755 "${SCRIPTS[@]}"
for script in "${SCRIPTS[@]}"; do
    bash -n "${script}"
done
command -v flatpak gdbus pgrep

systemctl enable peanutos-flatpaks.service
