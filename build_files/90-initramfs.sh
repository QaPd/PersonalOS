#!/usr/bin/env bash
#
# Rebuild the early boot image so the PeanutOS boot screen logo shows up.
# Same steps Bazzite uses for its own build (build_files/build-initramfs.sh).

set -xeuo pipefail

QUALIFIED_KERNEL="$(dnf5 repoquery --installed --queryformat='%{evr}.%{arch}' kernel | tail -n1)"
if [[ -z "${QUALIFIED_KERNEL}" || ! -d "/usr/lib/modules/${QUALIFIED_KERNEL}" ]]; then
    QUALIFIED_KERNEL="$(find /usr/lib/modules -mindepth 1 -maxdepth 1 -printf '%f\n' | sort -V | tail -n1)"
fi
INITRAMFS="/usr/lib/modules/${QUALIFIED_KERNEL}/initramfs.img"
echo "Rebuilding ${INITRAMFS}"

# Keep build-specific details out of the boot image (smaller update downloads).
OS_RELEASE=/usr/lib/os-release
TMP_OS_RELEASE="$(mktemp --tmpdir 'os-release-XXXXXXXXXX')"
cp "${OS_RELEASE}" "${TMP_OS_RELEASE}"
sed -Ei -e '/^((OSTREE_)?(IMAGE_)?VERSION|PRETTY_NAME|BUILD_ID|BOOTLOADER_NAME|IMAGE_ID)=/d' "${OS_RELEASE}"

DRACUT_NO_XATTR=1 /usr/bin/dracut \
    --no-hostonly \
    --kver "${QUALIFIED_KERNEL}" \
    --reproducible \
    --add fido2 \
    -f "${INITRAMFS}"

cp "${TMP_OS_RELEASE}" "${OS_RELEASE}"
rm -f "${TMP_OS_RELEASE}"
chmod 0600 "${INITRAMFS}"
