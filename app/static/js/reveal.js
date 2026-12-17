// Staggered headline word reveal + scroll-triggered IntersectionObserver reveals. OWNER: R4.
(function () {
  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 1. Headline staggered word reveal (blur + rise + fade, 60 ms stagger)
  var headlines = document.querySelectorAll("[data-reveal-words]");
  headlines.forEach(function (el) {
    var fullText = (el.textContent || "").replace(/\s+/g, " ").trim();
    if (fullText && !el.getAttribute("aria-label")) {
      el.setAttribute("aria-label", fullText);
    }
    if (reduced) return;

    var wordIndex = 0;
    var nodes = Array.prototype.slice.call(el.childNodes);
    el.innerHTML = "";

    nodes.forEach(function (node) {
      if (node.nodeType === 3) {
        var parts = node.textContent.split(/(\s+)/);
        parts.forEach(function (part) {
          if (!part) return;
          if (/^\s+$/.test(part)) {
            el.appendChild(document.createTextNode(" "));
          } else {
            var span = document.createElement("span");
            span.className = "reveal-word";
            span.setAttribute("aria-hidden", "true");
            span.textContent = part;
            span.style.transitionDelay = (wordIndex * 60) + "ms";
            wordIndex++;
            el.appendChild(span);
          }
        });
      } else if (node.nodeType === 1) {
        if (node.tagName === "BR") {
          el.appendChild(document.createElement("br"));
        } else {
          var subParts = (node.textContent || "").trim().split(/\s+/);
          subParts.forEach(function (w, idx) {
            if (!w) return;
            var clone = node.cloneNode(false);
            clone.classList.add("reveal-word");
            clone.setAttribute("aria-hidden", "true");
            clone.textContent = w;
            clone.style.transitionDelay = (wordIndex * 60) + "ms";
            wordIndex++;
            el.appendChild(clone);
            if (idx < subParts.length - 1) {
              el.appendChild(document.createTextNode(" "));
            }
          });
        }
      }
    });

    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        el.querySelectorAll(".reveal-word").forEach(function (w) {
          w.classList.add("is-visible");
        });
      });
    });
  });

  // 2. Scroll reveal for sections and cards
  var revealEls = document.querySelectorAll("[data-reveal]");
  if (reduced || !("IntersectionObserver" in window)) {
    revealEls.forEach(function (el) { el.classList.add("is-visible"); });
    return;
  }

  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting) {
        var delay = entry.target.getAttribute("data-reveal-delay");
        if (delay) entry.target.style.transitionDelay = delay + "ms";
        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.12, rootMargin: "0px 0px -32px 0px" });

  revealEls.forEach(function (el) { observer.observe(el); });
})();
