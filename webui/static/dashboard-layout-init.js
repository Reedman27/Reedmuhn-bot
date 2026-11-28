/* Set the selected dashboard before CSS paints. Original stays the default.
   Retired values (e.g. "adminator") fall back to it. */
(function () {
    var allowed = { original: true, wii: true, ps3: true };
    var selected = "original";
    try {
        var saved = localStorage.getItem("reedmuhn-dashboard-layout");
        if (allowed[saved] === true) selected = saved;
    } catch (error) {
        selected = "original";
    }
    document.documentElement.dataset.dashboardLayout = selected;
})();
