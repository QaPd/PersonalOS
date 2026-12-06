#!/usr/bin/env bash
#
# The PeanutOS look (KDE Plasma).
#
#   - "PeanutOS Shell" global theme as the default: colors, Papirus-Light icons, DM Sans font,
#     PeanutOS cursors, splash screen, wallpaper and the floating taskbar.
#     Its files: system_files/usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/
#   - Night wallpaper on the login and lock screens, PeanutOS boot screen, log-out popup and terminal colors.
#   - Bazzite's welcome app, tips, terminal logo colors and pinned apps swapped for PeanutOS ones.
#
# Accounts that already exist get the look at their next login: system_files/usr/libexec/peanutos-apply-look

set -xeuo pipefail

LOOK=org.peanutos.shell.desktop
ICONS=Papirus-Light
CURSORS=PeanutOS-Cursors
WALLPAPER_NIGHT=/usr/share/wallpapers/PeanutShell/contents/images_dark/3840x2160.jpg
FONT="DM Sans,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
SMALL_FONT="DM Sans,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
TITLE_FONT="DM Sans,10,-1,5,600,0,0,0,0,0,0,0,0,0,0,1"
KDE_PROFILE=/usr/share/kde-settings/kde-profile/default/xdg
SHELL_PACKAGE=/usr/share/plasma/shells/org.kde.plasma.desktop/contents
UPDATES="${SHELL_PACKAGE}/updates"
LAYOUT=/usr/share/plasma/layout-templates/org.kde.plasma.desktop.defaultPanel/contents/layout.js

# --- Defaults for every account (and the login screen) ------------------------
for XDG in /etc/xdg "${KDE_PROFILE}"; do
    [[ -d "${XDG}" ]] || continue
    KDEGLOBALS="${XDG}/kdeglobals"
    kwriteconfig6 --file "${KDEGLOBALS}" --group KDE --key LookAndFeelPackage "${LOOK}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group KDE --key widgetStyle Breeze
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key ColorScheme PeanutShell
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key font "${FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key menuFont "${FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key toolBarFont "${FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group General --key smallestReadableFont "${SMALL_FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group WM --key activeFont "${TITLE_FONT}"
    kwriteconfig6 --file "${KDEGLOBALS}" --group Icons --key Theme "${ICONS}"
    kwriteconfig6 --file "${XDG}/kcminputrc" --group Mouse --key cursorTheme "${CURSORS}"
done
kwriteconfig6 --file /etc/xdg/ksplashrc --group KSplash --key Theme "${LOOK}"
kwriteconfig6 --file /etc/xdg/plasmarc --group Theme --key name default

# The font, ready for apps to use.
fc-cache -f /usr/share/fonts/dm-sans

# Cursors for apps that don't ask KDE (the "default" cursor theme).
test -f "/usr/share/icons/${CURSORS}/cursors/left_ptr"
mkdir -p /usr/share/icons/default
rm -f /usr/share/icons/default/index.theme
printf '[Icon Theme]\nInherits=%s\n' "${CURSORS}" >/usr/share/icons/default/index.theme

# --- Lock screen and login screen: the night wallpaper --------------------------
kwriteconfig6 --file /etc/xdg/kscreenlockerrc --group Greeter --key WallpaperPlugin org.kde.image
kwriteconfig6 --file /etc/xdg/kscreenlockerrc --group Greeter --group Wallpaper --group org.kde.image \
    --group General --key Image "file://${WALLPAPER_NIGHT}"
# Plasma Login Manager stacks its settings files so that /etc/plasmalogin.conf.d is read first and
# Bazzite's /usr/lib/plasmalogin/defaults.conf (with the Bazzite wallpaper) wins over it. So the
# PeanutOS wallpaper goes into defaults.conf itself, and into
# system_files/usr/lib/plasmalogin/plasmalogin.conf.d/zz-peanutos.conf, which is read last.
# Only /etc/plasmalogin.conf, where System Settings saves your own choice, comes before both.
PLM_DEFAULTS=/usr/lib/plasmalogin/defaults.conf
if [[ -d /usr/lib/plasmalogin ]]; then
    kwriteconfig6 --file "${PLM_DEFAULTS}" --group Greeter --key WallpaperPluginId org.kde.image
    for key in Image PreviewImage; do
        kwriteconfig6 --file "${PLM_DEFAULTS}" --group Greeter --group Wallpaper --group org.kde.image \
            --group General --key "${key}" "file://${WALLPAPER_NIGHT}"
    done
    grep -q "${WALLPAPER_NIGHT}" "${PLM_DEFAULTS}"
    echo "Login screen settings:" && cat "${PLM_DEFAULTS}" /usr/lib/plasmalogin/plasmalogin.conf.d/*.conf
fi
# If the image uses SDDM instead, set its background too.
if [[ -d /usr/share/sddm/themes/breeze ]]; then
    printf '[General]\nbackground=%s\n' "${WALLPAPER_NIGHT}" >/usr/share/sddm/themes/breeze/theme.conf.user
fi
echo "Login manager: $(ls /usr/lib/systemd/system | grep -E '^(plasmalogin|sddm)\.service$' || echo unknown)"

# --- Log-out popup ----------------------------------------------------------------
# KDE keeps the log-out screen in the desktop shell package. Swap in the PeanutOS popup only
# if that package still looks the way it was written for (Plasma 6.8), otherwise keep KDE's.
LOGOUT="${SHELL_PACKAGE}/logout"
if [[ -f "${LOGOUT}/Logout.qml" && -f "${LOGOUT}/LogoutControls.qml" && -f "${LOGOUT}/timer.js" ]]; then
    cp -a /usr/share/peanutos/logout/. "${LOGOUT}/"
else
    echo "::warning title=Log-out popup not installed::KDE's log-out screen files have moved; keeping KDE's version."
fi

# --- Boot screen (Plymouth) ---------------------------------------------------------
# The PeanutOS theme (system_files/usr/share/plymouth/themes/peanutos) borrows the password box
# images from Fedora's spinner theme, which are made for a dark background too.
BOOT=/usr/share/plymouth/themes/peanutos
for IMAGE in lock entry bullet box capslock keyboard keymap-render; do
    if [[ -f "/usr/share/plymouth/themes/spinner/${IMAGE}.png" ]]; then
        cp "/usr/share/plymouth/themes/spinner/${IMAGE}.png" "${BOOT}/"
    fi
done
if [[ -f "${BOOT}/lock.png" && -f "${BOOT}/entry.png" && -f "${BOOT}/bullet.png" ]]; then
    mkdir -p /etc/plymouth
    kwriteconfig6 --file /etc/plymouth/plymouthd.conf --group Daemon --key Theme peanutos
else
    echo "::warning title=Boot screen not switched::Fedora's spinner images are missing; keeping the current boot screen."
fi

# --- Terminal (Konsole) ---------------------------------------------------------------
kwriteconfig6 --file /etc/xdg/konsolerc --group "Desktop Entry" --key DefaultProfile PeanutOS.profile

# --- Accounts that already exist --------------------------------------------------------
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

# --- Bazzite leftovers --------------------------------------------------------------------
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
