// Theme switcher, navbar scroll state, mobile drawer & top scroll progress bar. OWNER: R4.
(function () {
  var themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      var current = document.documentElement.getAttribute("data-theme") || "dark";
      var next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        localStorage.setItem("lc-theme", next);
      } catch (e) { /* private browsing */ }
      window.dispatchEvent(new CustomEvent("lc-theme-change", { detail: { theme: next } }));
    });
  }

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
    if (navbar) {
      navbar.classList.toggle("scrolled", y > 20);
    }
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
