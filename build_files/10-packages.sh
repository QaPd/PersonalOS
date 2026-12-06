#!/usr/bin/env bash
#
# Extra packages baked into PeanutOS.
# Apps you use day to day (Blender, Godot, Discord...) come later as Flatpaks.

set -xeuo pipefail

# Papirus: the base icon set PeanutOS customizes over time.
dnf5 install -y papirus-icon-theme
dnf5 install -y --skip-unavailable papirus-icon-theme-dark papirus-icon-theme-light
