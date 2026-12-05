// Nastaví tému HNEĎ (skôr než sa vykreslí CSS), aby pri načítaní stránky
// nebolo na zlomok sekundy vidieť opačnú tému (tzv. "flash of wrong theme").
(function () {
    try {
        if (localStorage.getItem("theme") === "dark") {
            document.documentElement.setAttribute("data-theme", "dark");
        }
    } catch (error) {
        // localStorage nemusí byť dostupný (napr. súkromný režim).
    }
})();
