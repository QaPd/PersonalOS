// PeanutOS: switch existing accounts to the Papirus icons, once.
// Skipped if you've already picked an icon theme other than KDE's default (Breeze).
// The theme name below is filled in by build_files/30-kde-defaults.sh.
(function () {
    try {
        const icons = ConfigFile("kdeglobals");
        icons.group = "Icons";
        const current = icons.readEntry("Theme");
        if (!current || current === "breeze" || current === "breeze-dark") {
            icons.writeEntry("Theme", "@ICON_THEME@");
        }
    } catch (e) {
        print("PeanutOS icon setup skipped: " + e);
    }
})();
