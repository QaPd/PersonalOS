#!/usr/bin/env bash
#
# The PeanutOS look (KDE Plasma).
#
#   - "PeanutOS Shell" global theme as the default: colors, Papirus-Light icons,
#     DM Sans font, splash screen, wallpaper and the floating taskbar.
#     Its files: system_files/usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/
#   - The same wallpaper on the login and lock screens.
#   - Bazzite's welcome app, terminal logo color and pinned apps swapped for PeanutOS ones.
#
# Accounts that already exist get the look once, the next time they log in:
# system_files/usr/libexec/peanutos-apply-look

set -xeuo pipefail

LOOK=org.peanutos.shell.desktop
ICONS=Papirus-Light
WALLPAPER=/usr/share/wallpapers/PeanutShell/contents/images/3840x2160.jpg
FONT="DM Sans,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
SMALL_FONT="DM Sans,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
TITLE_FONT="DM Sans,10,-1,5,600,0,0,0,0,0,0,0,0,0,0,1"
UPDATES=/usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates
LAYOUT=/usr/share/plasma/layout-templates/org.kde.plasma.desktop.defaultPanel/contents/layout.js

# --- Defaults for every account ----------------------------------------------
for KDEGLOBALS in /etc/xdg/kdeglobals /usr/share/kde-settings/kde-profile/default/xdg/kdeglobals; do
    [[ -d "$(dirname "${KDEGLOBALS}")" ]] || continue
    kwriteconfig6 --file "${KDEGLOBALS}" --group KDE --key LookAndFeelPackage "${LOOK}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group KDE --key widgetStyle Breeze
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key ColorScheme PeanutShell
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key font "${FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key menuFont "${FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key toolBarFont "${FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key smallestReadableFont "${SMALL_FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group WM --key activeFont "${TITLE_FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group Icons --key Theme "${ICONS}"
done
kwriteconfig6 --file /etc/xdg/ksplashrc --group KSplash --key Theme "${LOOK}"
kwriteconfig6 --file /etc/xdg/plasmarc --group Theme --key name default

# The new font, ready for apps to use.
fc-cache -f /usr/share/fonts/dm-sans

# --- Lock screen and login screen backgrounds --------------------------------
kwriteconfig6 --file /etc/xdg/kscreenlockerrc --group Greeter --key WallpaperPlugin org.kde.image
kwriteconfig6 --file /etc/xdg/kscreenlockerrc --group Greeter --group Wallpaper --group org.kde.image \
    --group General --key Image "file://${WALLPAPER}"
# Plasma Login Manager reads system_files/etc/plasmalogin.conf.d/peanutos.conf.
# If the image uses SDDM instead, set its background too.
if [[ -d /usr/share/sddm/themes/breeze ]]; then
    printf '[General]\nbackground=%s\n' "${WALLPAPER}" >/usr/share/sddm/themes/breeze/theme.conf.user
fi
echo "Login manager: $(ls /usr/lib/systemd/system | grep -E '^(plasmalogin|sddm)\.service$' || echo unknown)"

# --- Accounts that already exist ---------------------------------------------
chmod 0755 /usr/libexec/peanutos-apply-look
# One-time Papirus switch from the first PeanutOS version, now the light variant.
sed -i "s/@ICON_THEME@/${ICONS}/" "${UPDATES}/peanutos-icons.js"

# Panels made from KDE's default layout also get the peanut start button.
if [[ -f "${LAYOUT}" ]]; then
    {
        echo
        cat "${UPDATES}/peanutos-start-button.js"
    } >>"${LAYOUT}"
fi

# --- Bazzite leftovers --------------------------------------------------------
# Bazzite's welcome app (new accounts; existing ones are handled at login).
rm -f /etc/skel/.config/autostart/bazzite-portal.desktop

# Terminal: fastfetch shows the peanut logo (system_files) in peanut colors.
chmod 0755 /usr/libexec/bazzite-bling-fastfetch
FASTFETCH=/usr/share/ublue-os/bazzite/fastfetch.jsonc
if [[ -f "${FASTFETCH}" ]]; then
    sed -i -E \
        -e 's/"1": "[^"]*"/"1": "38;2;222;160;90"/' \
        -e 's/"light_blue"/"38;2;200;112;31"/g' \
        -e 's/"magenta"/"38;2;222;160;90"/g' \
        "${FASTFETCH}"
fi

# Terminal welcome text: PeanutOS tips instead of Bazzite's (template in system_files).
rm -f /usr/share/ublue-os/motd/tips/10-ublue.md /usr/share/ublue-os/motd/tips/20-bazzite.md

# App menu: hide Bazzite's forum and docs shortcuts.
for APP in /usr/share/applications/discourse.desktop /usr/share/applications/bazzite-documentation.desktop; do
    if [[ -f "${APP}" ]]; then
        kwriteconfig6 --file "${APP}" --group "Desktop Entry" --key NoDisplay true
    fi
done
