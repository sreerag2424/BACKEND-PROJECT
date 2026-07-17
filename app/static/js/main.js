document.addEventListener("DOMContentLoaded", function () {
    const body = document.body;
    const themeToggleBtn = document.getElementById("themeToggleBtn");
    const themeIcon = document.getElementById("themeIcon");

    // Retrieve saved theme preference or default to dark-theme
    const savedTheme = localStorage.getItem("theme") || "dark-theme";
    
    if (savedTheme === "light-theme") {
        body.classList.add("light-theme");
        body.classList.remove("dark-theme");
        if (themeIcon) {
            themeIcon.classList.replace("fa-moon", "fa-sun");
            themeIcon.classList.replace("text-warning", "text-danger");
        }
    } else {
        body.classList.add("dark-theme");
        body.classList.remove("light-theme");
        if (themeIcon) {
            themeIcon.classList.replace("fa-sun", "fa-moon");
            themeIcon.classList.replace("text-danger", "text-warning");
        }
    }

    if (themeToggleBtn) {
        themeToggleBtn.addEventListener("click", function () {
            if (body.classList.contains("dark-theme")) {
                // Switch to light theme
                body.classList.replace("dark-theme", "light-theme");
                localStorage.setItem("theme", "light-theme");
                if (themeIcon) {
                    themeIcon.classList.replace("fa-moon", "fa-sun");
                    themeIcon.classList.replace("text-warning", "text-danger");
                }
            } else {
                // Switch to dark theme
                body.classList.replace("light-theme", "dark-theme");
                localStorage.setItem("theme", "dark-theme");
                if (themeIcon) {
                    themeIcon.classList.replace("fa-sun", "fa-moon");
                    themeIcon.classList.replace("text-danger", "text-warning");
                }
            }
        });
    }
});
