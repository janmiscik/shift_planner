// Spoločné skripty appky. Sú v samostatnom súbore, aby šablóny
// nepotrebovali inline handlery (onchange/onsubmit) a dala sa nasadiť
// prísna Content-Security-Policy.
//
// Atribúty v šablónach:
//   data-autosubmit            <select>/<input> - po zmene odošle formulár,
//   data-confirm="text"        <form> - pred odoslaním sa opýta na potvrdenie,
//   data-load-departments      <select> - po zmene zavolá loadDepartments(),
//   data-toggle-times          <input> - po zmene zavolá toggleTimes(),
//   data-toggle-branches       <select> - po zmene zavolá toggleBranches().
(function () {
    document.addEventListener("change", function (event) {
        var element = event.target;

        if (!element || !element.hasAttribute) {
            return;
        }

        if (element.hasAttribute("data-autosubmit") && element.form) {
            element.form.submit();
        }

        if (
            element.hasAttribute("data-load-departments") &&
            typeof window.loadDepartments === "function"
        ) {
            window.loadDepartments(element.value);
        }

        if (
            element.hasAttribute("data-toggle-times") &&
            typeof window.toggleTimes === "function"
        ) {
            window.toggleTimes(element);
        }

        if (
            element.hasAttribute("data-toggle-branches") &&
            typeof window.toggleBranches === "function"
        ) {
            window.toggleBranches();
        }
    });

    document.addEventListener("submit", function (event) {
        var message = event.target.getAttribute
            ? event.target.getAttribute("data-confirm")
            : null;

        if (message && !window.confirm(message)) {
            event.preventDefault();
        }
    });

    // Prepínač svetlého/tmavého režimu.
    var toggle = document.getElementById("theme-toggle");
    var icon = document.getElementById("theme-toggle-icon");
    var root = document.documentElement;

    if (!toggle || !icon) {
        return;
    }

    function updateIcon() {
        icon.textContent =
            root.getAttribute("data-theme") === "dark" ? "☀️" : "🌙";
    }

    updateIcon();

    toggle.addEventListener("click", function () {
        var isDark = root.getAttribute("data-theme") === "dark";

        if (isDark) {
            root.removeAttribute("data-theme");
        } else {
            root.setAttribute("data-theme", "dark");
        }

        try {
            localStorage.setItem("theme", isDark ? "light" : "dark");
        } catch (error) {
            // bez localStorage sa téma len nezapamätá
        }

        updateIcon();
    });
})();
