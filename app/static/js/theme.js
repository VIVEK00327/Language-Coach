// Theme switcher, keyboard 'T' shortcut, navbar scroll state & mobile menu. OWNER: R4.
(function () {
  function toggleTheme() {
    var current = document.documentElement.getAttribute("data-theme") || "dark";
    var next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("lc-theme", next); } catch (e) { /* private browsing */ }
    window.dispatchEvent(new CustomEvent("lc-theme-change", { detail: { theme: next } }));
  }

  var themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) themeBtn.addEventListener("click", toggleTheme);

  // Expose helper & global 'T' shortcut (ignoring inputs/selects/textareas)
  window.LanguageCoachToggleTheme = toggleTheme;
  document.addEventListener("keydown", function (e) {
    var tag = e.target && e.target.tagName ? e.target.tagName.toLowerCase() : "";
    if (tag === "input" || tag === "textarea" || tag === "select" || (e.target && e.target.isContentEditable)) return;
    if (!e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "t" || e.key === "T")) {
      e.preventDefault();
      toggleTheme();
    }
  });

  var mobileBtn = document.getElementById("mobile-toggle");
  var drawer = document.getElementById("mobile-drawer");
  if (mobileBtn && drawer) {
    mobileBtn.addEventListener("click", function () {
      var isOpen = drawer.classList.toggle("open");
      mobileBtn.setAttribute("aria-expanded", String(isOpen));
      drawer.setAttribute("aria-hidden", String(!isOpen));
    });
  }

  var navbar = document.getElementById("navbar");
  var progressBar = document.getElementById("scroll-progress");
  var ticking = false;

  function updateScrollUI() {
    ticking = false;
    var y = window.scrollY || window.pageYOffset || 0;
    if (navbar) navbar.classList.toggle("scrolled", y > 20);
    if (progressBar) {
      var docH = document.documentElement.scrollHeight - window.innerHeight;
      var ratio = docH > 0 ? Math.min(1, Math.max(0, y / docH)) : 0;
      progressBar.style.transform = "scaleX(" + ratio.toFixed(4) + ")";
    }
  }

  window.addEventListener("scroll", function () {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(updateScrollUI);
    }
  }, { passive: true });

  updateScrollUI();
})();
