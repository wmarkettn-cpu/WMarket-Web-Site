// Replays the last saved site theme before React loads (see src/lib/themes.js).
try {
    var t = JSON.parse(localStorage.getItem("wm-theme") || "null"), h = document.documentElement;
    if (t && t.vars) {
        for (var k in t.vars) h.style.setProperty(k, t.vars[k]);
        h.setAttribute("data-style", t.style); h.setAttribute("data-mode", t.mode); h.style.colorScheme = t.mode;
    }
} catch (e) {}
