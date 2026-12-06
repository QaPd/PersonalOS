#!/usr/bin/env bash
#
# Extra packages baked into PeanutOS.
# Apps you use day to day (Blender, Godot, Discord...) come later as Flatpaks.

set -xeuo pipefail

# Papirus: the base icon set PeanutOS customizes over time.
# Papirus-Light is the one the PeanutOS Shell look uses, so the build stops if it's missing.
dnf5 install -y papirus-icon-theme papirus-icon-theme-light
dnf5 install -y --skip-unavailable papirus-icon-theme-dark

# Peanut, the assistant: Python with GTK and WebKit for its window, skopeo to check for updates.
dnf5 install -y python3-gobject webkit2gtk4.1 skopeo gnupg2

# The Claude app's Cowork mode runs its tasks in a small virtual machine.
dnf5 install -y --skip-unavailable qemu-system-x86-core edk2-ovmf virtiofsd
