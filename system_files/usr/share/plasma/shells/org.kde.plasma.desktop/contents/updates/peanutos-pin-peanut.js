// PeanutOS: pin Peanut, the assistant, first on every taskbar (once per account).
(function () {
    var launcher = "applications:org.peanutos.Peanut.desktop";
    var allPanels = panels();
    for (var i = 0; i < allPanels.length; ++i) {
        var widgets = allPanels[i].widgets();
        for (var j = 0; j < widgets.length; ++j) {
            var widget = widgets[j];
            if (widget.type !== "org.kde.plasma.icontasks" && widget.type !== "org.kde.plasma.taskmanager") {
                continue;
            }
            widget.currentConfigGroup = ["General"];
            var launchers = widget.readConfig("launchers", []);
            if (typeof launchers === "string") {
                launchers = launchers.length ? launchers.split(",") : [];
            }
            if (launchers.indexOf(launcher) === -1) {
                launchers.unshift(launcher);
                widget.writeConfig("launchers", launchers);
                widget.reloadConfig();
            }
        }
    }
})();
