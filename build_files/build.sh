#!/bin/bash
#
# PeanutOS build. Runs inside the image while GitHub builds it.
# Each step lives in its own script so it's easy to find and change.

set -ouex pipefail

export IMAGE_NAME="${IMAGE_NAME:-peanutos-nvidia}"
export IMAGE_VENDOR="${IMAGE_VENDOR:-qapd}"

# 1. Copy PeanutOS's own files (logos, settings) into the system.
cp -avf "/ctx/system_files"/. /

# 2. The steps.
bash /ctx/10-packages.sh
bash /ctx/20-branding.sh
bash /ctx/30-look.sh
bash /ctx/40-assistant.sh
bash /ctx/50-apps.sh
bash /ctx/90-initramfs.sh
