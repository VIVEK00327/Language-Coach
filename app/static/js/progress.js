// Progress dashboard page logic: count-up stats & animated canvas trend chart. OWNER: R4.
(function () {
  var totalEl = document.getElementById("stat-total");
  var avgEl = document.getElementById("stat-average");
  var topLangEl = document.getElementById("stat-top-lang");
  var emptyEl = document.getElementById("progress-empty");
  var tableEl = document.getElementById("progress-table");
  var tbodyEl = document.getElementById("progress-tbody");
  var refreshBtn = document.getElementById("refresh-history");
  var chartCanvas = document.getElementById("score-chart");
  var chartEmpty = document.getElementById("chart-empty");

  if (!totalEl) return;

  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var lastAttempts = [];

  function animateValue(el, target, suffix) {
    if (!el) return;
    suffix = suffix || "";
    if (reduced || target <= 0) {
      el.textContent = target + suffix;
      return;
    }
    var dur = 650;
    var t0 = performance.now();
    function step(now) {
      var p = Math.min(1, (now - t0) / dur);
      var eased = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(target * eased) + suffix;
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  async function load() {
    try {
      var res = await fetch("/api/progress");
      if (!res.ok) return;
      var attempts = await res.json();
      lastAttempts = attempts || [];

      animateValue(totalEl, lastAttempts.length, "");

      if (!lastAttempts || lastAttempts.length === 0) {
        avgEl.textContent = "0%";
        topLangEl.textContent = "—";
        if (emptyEl) emptyEl.classList.remove("hidden");
        if (tableEl) tableEl.classList.add("hidden");
        if (chartCanvas) chartCanvas.classList.add("hidden");
        if (chartEmpty) chartEmpty.classList.remove("hidden");
        return;
      }

      if (emptyEl) emptyEl.classList.add("hidden");
      if (tableEl) tableEl.classList.remove("hidden");

      var sum = 0, langC = {};
      lastAttempts.forEach(function (a) {
        sum += (a.overall_score || 0);
        var l = a.language || "unknown";
        langC[l] = (langC[l] || 0) + 1;
      });
      animateValue(avgEl, Math.round(sum / lastAttempts.length), "%");

      var topL = "—", maxC = 0;
      Object.keys(langC).forEach(function (lang) {
        if (langC[lang] > maxC) { maxC = langC[lang]; topL = lang.charAt(0).toUpperCase() + lang.slice(1); }
      });
      topLangEl.textContent = topL;

      tbodyEl.innerHTML = lastAttempts.map(function (r) {
        var s = Math.round(r.overall_score || 0);
        var bc = s >= 70 ? "badge-high" : (s >= 40 ? "badge-medium" : "badge-low");
        var verdict = s >= 70 ? "Native match" : (s >= 40 ? "Near miss" : "Needs practice");
        var d = r.created_at || "";
        if (d.length > 16) d = d.replace("T", " ");
        return '<tr><td><small class="muted-text">' + d + '</small></td><td><span class="lang-pill">' + r.language + '</span></td><td><strong>' + r.target_text + '</strong></td><td><span class="score-badge ' + bc + '">' + s + '%</span></td><td><small class="muted-text">' + verdict + "</small></td></tr>";
      }).join("");

      drawScoreChart(lastAttempts, !reduced);
    } catch (err) {
      console.warn("Failed to load progress dashboard:", err);
    }
  }

  function drawScoreChart(attempts, animate) {
    if (!chartCanvas) return;
    if (attempts.length < 2) {
      chartCanvas.classList.add("hidden");
      if (chartEmpty) chartEmpty.classList.remove("hidden");
      return;
    }
    chartCanvas.classList.remove("hidden");
    if (chartEmpty) chartEmpty.classList.add("hidden");

    var ctx = chartCanvas.getContext("2d");
    var dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    var rect = chartCanvas.parentElement.getBoundingClientRect();
    var w = Math.max(260, rect.width);
    var h = 220;

    chartCanvas.width = Math.floor(w * dpr);
    chartCanvas.height = Math.floor(h * dpr);
    chartCanvas.style.width = w + "px";
    chartCanvas.style.height = h + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    var pad = { top: 20, right: 20, bottom: 32, left: 42 };
    var plotW = w - pad.left - pad.right;
    var plotH = h - pad.top - pad.bottom;

    var pts = attempts.slice().reverse().map(function (a) { return Math.round(a.overall_score || 0); });
    var coords = pts.map(function (v, i) {
      return {
        x: pad.left + (i / (pts.length - 1)) * plotW,
        y: pad.top + plotH * (1 - v / 100)
      };
    });

    var cs = getComputedStyle(document.documentElement);
    var violet = cs.getPropertyValue("--accent-violet").trim() || "#7c3aed";
    var cyan = cs.getPropertyValue("--accent-cyan").trim() || "#06b6d4";
    var muted = cs.getPropertyValue("--text-muted").trim() || "#999";
    var border = cs.getPropertyValue("--surface-border").trim() || "#333";

    var t0 = performance.now();
    var dur = 700;

    function render(progress) {
      ctx.clearRect(0, 0, w, h);

      // Grid lines
      ctx.strokeStyle = border;
      ctx.lineWidth = 1;
      for (var g = 0; g <= 100; g += 25) {
        var gy = pad.top + plotH * (1 - g / 100);
        ctx.beginPath(); ctx.moveTo(pad.left, gy); ctx.lineTo(pad.left + plotW, gy); ctx.stroke();
        ctx.fillStyle = muted; ctx.font = "11px sans-serif"; ctx.textAlign = "right";
        ctx.fillText(g + "%", pad.left - 8, gy + 4);
      }

      var maxX = pad.left + plotW * progress;
      ctx.save();
      ctx.beginPath();
      ctx.rect(pad.left - 8, 0, (maxX - pad.left) + 16, h);
      ctx.clip();

      // Smooth curve line + soft gradient fill under curve
      var lineGrad = ctx.createLinearGradient(pad.left, 0, pad.left + plotW, 0);
      lineGrad.addColorStop(0, violet);
      lineGrad.addColorStop(1, cyan);

      ctx.beginPath();
      coords.forEach(function (pt, idx) {
        if (idx === 0) ctx.moveTo(pt.x, pt.y);
        else {
          var prev = coords[idx - 1];
          var midX = (prev.x + pt.x) / 2;
          ctx.bezierCurveTo(midX, prev.y, midX, pt.y, pt.x, pt.y);
        }
      });
      ctx.strokeStyle = lineGrad;
      ctx.lineWidth = 2.8;
      ctx.stroke();

      // Area fill
      ctx.lineTo(coords[coords.length - 1].x, pad.top + plotH);
      ctx.lineTo(coords[0].x, pad.top + plotH);
      ctx.closePath();
      var areaGrad = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
      areaGrad.addColorStop(0, "rgba(124, 58, 237, 0.22)");
      areaGrad.addColorStop(1, "rgba(6, 182, 212, 0.0)");
      ctx.fillStyle = areaGrad;
      ctx.fill();

      // Dots
      coords.forEach(function (pt) {
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 4.2, 0, Math.PI * 2);
        ctx.fillStyle = cyan;
        ctx.fill();
      });

      ctx.restore();

      ctx.fillStyle = muted; ctx.font = "11px sans-serif"; ctx.textAlign = "center";
      ctx.fillText("Practice Attempts (Oldest to Latest)", pad.left + plotW / 2, h - 6);
    }

    if (!animate) {
      render(1);
      return;
    }

    function animStep(now) {
      var p = Math.min(1, (now - t0) / dur);
      var eased = 1 - Math.pow(1 - p, 3);
      render(eased);
      if (p < 1 && !document.hidden) requestAnimationFrame(animStep);
      else if (p >= 1) render(1);
    }
    requestAnimationFrame(animStep);
  }

  window.addEventListener("lc-theme-change", function () {
    if (lastAttempts.length >= 2) drawScoreChart(lastAttempts, false);
  });

  document.addEventListener("DOMContentLoaded", load);
  if (refreshBtn) refreshBtn.addEventListener("click", load);
})();
