#!/usr/bin/env bash
#
# Put the PeanutOS name on the system.
# The logo files themselves come from system_files/.

set -xeuo pipefail

IMAGE_NAME="${IMAGE_NAME:?}"
IMAGE_VENDOR="${IMAGE_VENDOR:?}"
IMAGE_VENDOR="${IMAGE_VENDOR,,}" # registry paths must be lowercase

# 1. Tell Bazzite's tools which image this is, so the update tools,
#    the terminal welcome text and fastfetch point at PeanutOS.
#    The name keeps "nvidia" in it on NVIDIA builds: Bazzite's tools look for it.
IMAGE_INFO=/usr/share/ublue-os/image-info.json
if [[ -f "${IMAGE_INFO}" ]]; then
    TMP_INFO="$(mktemp)"
    jq --arg name "${IMAGE_NAME}" --arg vendor "${IMAGE_VENDOR}" \
        '."image-name" = $name
         | ."image-vendor" = $vendor
         | ."image-ref" = "ostree-image-signed:docker://ghcr.io/\($vendor)/\($name)"' \
        "${IMAGE_INFO}" >"${TMP_INFO}"
    cat "${TMP_INFO}" >"${IMAGE_INFO}"
    rm -f "${TMP_INFO}"
fi

# 2. os-release: the name and logo the system reports.
#    ID stays "bazzite" on purpose, so Bazzite's own scripts keep working.
OS_RELEASE=/usr/lib/os-release
set_os_release() {
    local key="$1" value="$2"
    if grep -q "^${key}=" "${OS_RELEASE}"; then
        sed -i "s|^${key}=.*|${key}=${value}|" "${OS_RELEASE}"
    else
        echo "${key}=${value}" >>"${OS_RELEASE}"
    fi
}
set_os_release NAME '"PeanutOS"'
set_os_release PRETTY_NAME '"PeanutOS"'
set_os_release LOGO 'peanutos-logo'
set_os_release DEFAULT_HOSTNAME '"peanutos"'
set_os_release HOME_URL '"https://github.com/QaPd/PersonalOS"'
set_os_release ANSI_COLOR '"0;38;2;222;160;90"'
sed -i 's|^BOOTLOADER_NAME="Bazzite|BOOTLOADER_NAME="PeanutOS|' "${OS_RELEASE}"

# 3. The name the boot menu uses.
if [[ -f /etc/system-release ]]; then
    sed -i 's/^Bazzite/PeanutOS/' /etc/system-release
fi

# 4. Make sure the new logo icons are picked up.
gtk-update-icon-cache -f /usr/share/icons/hicolor || true

cat "${OS_RELEASE}"
