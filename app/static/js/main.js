document.addEventListener("DOMContentLoaded", function () {
    const body = document.body;
    const themeToggleBtn = document.getElementById("themeToggleBtn");
    const themeIcon = document.getElementById("themeIcon");

    function resolveTheme(pref) {
        if (pref === "system") {
            return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches
                ? "light-theme"
                : "dark-theme";
        }
        return pref === "light-theme" || pref === "light" ? "light-theme" : "dark-theme";
    }

    function applyTheme(themeOrPref) {
        const theme = resolveTheme(themeOrPref);
        if (theme === "light-theme") {
            body.classList.add("light-theme");
            body.classList.remove("dark-theme");
            document.documentElement.setAttribute("data-bs-theme", "light");
            if (themeIcon) {
                themeIcon.classList.replace("fa-moon", "fa-sun");
                themeIcon.classList.replace("text-warning", "text-danger");
            }
        } else {
            body.classList.add("dark-theme");
            body.classList.remove("light-theme");
            document.documentElement.setAttribute("data-bs-theme", "dark");
            if (themeIcon) {
                themeIcon.classList.replace("fa-sun", "fa-moon");
                themeIcon.classList.replace("text-danger", "text-warning");
            }
        }
        window.dispatchEvent(new CustomEvent("themeChanged", { detail: { theme: theme } }));
    }

    // Expose globally so Settings page can apply Light / Dark / System immediately
    window.applyMrCoachTheme = function (pref) {
        localStorage.setItem("themePreference", pref);
        const resolved = resolveTheme(pref);
        localStorage.setItem("theme", resolved);
        applyTheme(pref);
    };

    const savedPref = localStorage.getItem("themePreference") || localStorage.getItem("theme") || "dark-theme";
    applyTheme(savedPref);

    if (window.matchMedia) {
        window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () {
            if (localStorage.getItem("themePreference") === "system") {
                applyTheme("system");
            }
        });
    }

    if (themeToggleBtn) {
        themeToggleBtn.addEventListener("click", function () {
            const currentTheme = body.classList.contains("dark-theme") ? "dark-theme" : "light-theme";
            const newTheme = currentTheme === "dark-theme" ? "light-theme" : "dark-theme";
            localStorage.setItem("themePreference", newTheme);
            localStorage.setItem("theme", newTheme);
            applyTheme(newTheme);
        });
    }
});
