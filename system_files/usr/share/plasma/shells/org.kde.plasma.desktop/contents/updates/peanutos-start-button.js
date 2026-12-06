// PeanutOS: put the peanut logo on the start button.
// Runs once for existing accounts, and is added to the default panel for new ones.
(function () {
    const peanutPanels = panels();
    for (let i = 0; i < peanutPanels.length; ++i) {
        const peanutWidgets = peanutPanels[i].widgets();
        for (let j = 0; j < peanutWidgets.length; ++j) {
            const widget = peanutWidgets[j];
            if (widget.type === "org.kde.plasma.kickoff"
                || widget.type === "org.kde.plasma.kicker"
                || widget.type === "org.kde.plasma.kickerdash") {
                widget.currentConfigGroup = ["General"];
                widget.writeConfig("icon", "peanutos-logo");
                widget.reloadConfig();
            }
        }
    }
})();
