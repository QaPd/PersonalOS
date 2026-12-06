#!/usr/bin/env bash
#
# KDE Plasma defaults for PeanutOS:
#   - Papirus icons
#   - the peanut logo on the start button
#
# New accounts get these from the default layout and theme.
# Accounts that already exist get them once, through Plasma's update scripts
# (they skip the icons if you've already picked your own).

set -xeuo pipefail

UPDATES=/usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates
LAYOUT=/usr/share/plasma/layout-templates/org.kde.plasma.desktop.defaultPanel/contents/layout.js

# --- Icons -------------------------------------------------------------------

# Find the default global theme, to tell whether it's dark or light.
LNF=""
for f in /etc/xdg/kdeglobals /usr/share/kde-settings/kde-profile/default/xdg/kdeglobals; do
    if [[ -f "${f}" ]]; then
        LNF="$(kreadconfig6 --file "${f}" --group KDE --key LookAndFeelPackage || true)"
        [[ -n "${LNF}" ]] && break
    fi
done
LNF="${LNF:-org.kde.breeze.desktop}"
LNF_DEFAULTS="/usr/share/plasma/look-and-feel/${LNF}/contents/defaults"
SCHEME=""
if [[ -f "${LNF_DEFAULTS}" ]]; then
    SCHEME="$(kreadconfig6 --file "${LNF_DEFAULTS}" --group kdeglobals --group General --key ColorScheme || true)"
fi
echo "Default global theme: ${LNF} (color scheme: ${SCHEME:-unknown})"

ICONS=Papirus-Dark
if [[ "${LNF}" == "org.kde.breeze.desktop" && "${SCHEME,,}" != *dark* ]]; then
    ICONS=Papirus
fi
if [[ ! -d "/usr/share/icons/${ICONS}" ]]; then
    ICONS=Papirus
fi
echo "PeanutOS icon theme: ${ICONS}"

# System-wide default, plus the default global theme's own default.
kwriteconfig6 --file /etc/xdg/kdeglobals --group Icons --key Theme "${ICONS}"
if [[ -d /usr/share/kde-settings/kde-profile/default/xdg ]]; then
    kwriteconfig6 --file /usr/share/kde-settings/kde-profile/default/xdg/kdeglobals \
        --group Icons --key Theme "${ICONS}"
fi
if [[ -f "${LNF_DEFAULTS}" ]]; then
    kwriteconfig6 --file "${LNF_DEFAULTS}" --group kdeglobals --group Icons --key Theme "${ICONS}"
fi

# Existing accounts: fill the chosen theme into the one-time update script.
sed -i "s/@ICON_THEME@/${ICONS}/" "${UPDATES}/peanutos-icons.js"

# --- Start button ------------------------------------------------------------

# New accounts: add the start-button script to the default panel layout.
if [[ -f "${LAYOUT}" ]]; then
    {
        echo
        cat "${UPDATES}/peanutos-start-button.js"
    } >>"${LAYOUT}"
fi
