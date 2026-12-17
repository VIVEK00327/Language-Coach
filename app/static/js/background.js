// Canvas aurora + voice-reactive flowing sound-wave ribbons. OWNER: R4.
// Performance safeguards: DPR capped at 1.5, reduced detail on mobile, paused when hidden or off-screen, static on reduced-motion.
(function () {
  var canvas = document.getElementById("aurora-canvas");
  if (!canvas) return;
  var ctx = canvas.getContext("2d");
  if (!ctx) return;

  var reducedMotionQuery = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  var isReducedMotion = reducedMotionQuery ? reducedMotionQuery.matches : false;

  var state = {
    width: 0,
    height: 0,
    dpr: 1,
    isMobile: false,
    isHidden: document.hidden,
    isInView: true,
    rafId: null,
    targetEnergy: 0,
    smoothEnergy: 0,
    calmMode: document.body.classList.contains("practice-calm"),
    t: 0,
    lastTs: 0
  };

  function getThemeMode() {
    return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
  }

  function resize() {
    state.dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    state.width = window.innerWidth;
    state.height = window.innerHeight;
    state.isMobile = state.width < 768;
    canvas.width = Math.floor(state.width * state.dpr);
    canvas.height = Math.floor(state.height * state.dpr);
    ctx.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);
    if (isReducedMotion) {
      drawFrame(0);
    }
  }

  function drawAuroraBlobs(w, h, t, energy, theme) {
    var calmScale = state.calmMode ? 0.55 : 1.0;
    var alphaBoost = (1 + energy * 0.65) * calmScale;

    var blobs = theme === "dark"
      ? [
          { x: 0.22, y: 0.22, r: 0.48, c: [124, 58, 237], a: 0.24, sx: 0.08, sy: 0.06, fx: 0.27, fy: 0.19 },
          { x: 0.78, y: 0.30, r: 0.44, c: [6, 182, 212], a: 0.18, sx: 0.09, sy: 0.07, fx: 0.21, fy: 0.25 },
          { x: 0.52, y: 0.78, r: 0.46, c: [236, 72, 153], a: 0.16, sx: 0.07, sy: 0.08, fx: 0.18, fy: 0.23 }
        ]
      : [
          { x: 0.22, y: 0.20, r: 0.50, c: [124, 58, 237], a: 0.13, sx: 0.07, sy: 0.05, fx: 0.25, fy: 0.18 },
          { x: 0.78, y: 0.28, r: 0.46, c: [6, 182, 212], a: 0.12, sx: 0.08, sy: 0.06, fx: 0.20, fy: 0.22 },
          { x: 0.50, y: 0.80, r: 0.48, c: [236, 72, 153], a: 0.10, sx: 0.06, sy: 0.07, fx: 0.16, fy: 0.21 }
        ];

    var count = state.isMobile ? 2 : blobs.length;
    var baseDim = Math.max(w, h);
    for (var i = 0; i < count; i++) {
      var b = blobs[i];
      var cx = (b.x + Math.sin(t * b.fx + i) * b.sx) * w;
      var cy = (b.y + Math.cos(t * b.fy + i * 1.3) * b.sy) * h;
      var rad = b.r * baseDim * (1 + energy * 0.12);
      var grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, rad);
      var alpha = Math.min(0.45, b.a * alphaBoost);
      grad.addColorStop(0, "rgba(" + b.c[0] + "," + b.c[1] + "," + b.c[2] + "," + alpha.toFixed(3) + ")");
      grad.addColorStop(1, "rgba(" + b.c[0] + "," + b.c[1] + "," + b.c[2] + ",0)");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);
    }
  }

  function drawWaveRibbons(w, h, t, energy, theme) {
    var ribbonCount = state.isMobile ? 2 : 3;
    var calmFactor = state.calmMode ? 0.52 : 1.0;
    var baseY = state.calmMode ? h * 0.54 : h * 0.58;
    var step = state.isMobile ? 24 : 14;

    var colors = theme === "dark"
      ? ["rgba(167,139,250,", "rgba(236,72,153,", "rgba(6,182,212,"]
      : ["rgba(124,58,237,", "rgba(236,72,153,", "rgba(6,182,212,"];

    for (var r = 0; r < ribbonCount; r++) {
      var freq = 0.0032 + r * 0.0012;
      var amp = (24 + r * 12) * calmFactor + energy * (68 + r * 24);
      var speed = (0.75 + r * 0.25) * (1 + energy * 1.4);
      var phase = r * 1.9;
      var strokeAlpha = (theme === "dark" ? 0.26 : 0.18) * calmFactor + energy * 0.36;

      ctx.beginPath();
      for (var x = 0; x <= w + step; x += step) {
        var env = Math.sin((x / Math.max(1, w)) * Math.PI);
        var y = baseY +
          Math.sin(x * freq + t * speed + phase) * amp * env +
          Math.cos(x * freq * 0.55 - t * speed * 0.7) * (amp * 0.42) * env;
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.lineWidth = 1.6 + energy * 1.8;
      ctx.strokeStyle = colors[r % colors.length] + Math.min(0.85, strokeAlpha).toFixed(3) + ")";
      ctx.stroke();
    }
  }

  function drawFrame(dt) {
    state.t += dt;
    state.smoothEnergy += (state.targetEnergy - state.smoothEnergy) * 0.14;

    var w = state.width;
    var h = state.height;
    if (!w || !h) return;

    ctx.clearRect(0, 0, w, h);
    var theme = getThemeMode();
    drawAuroraBlobs(w, h, state.t, state.smoothEnergy, theme);
    drawWaveRibbons(w, h, state.t, state.smoothEnergy, theme);
  }

  function tick(ts) {
    if (isReducedMotion || state.isHidden || !state.isInView) {
      state.rafId = null;
      return;
    }
    var dt = state.lastTs ? Math.min(0.05, (ts - state.lastTs) / 1000) : 0.016;
    state.lastTs = ts;
    drawFrame(dt);
    state.rafId = requestAnimationFrame(tick);
  }

  function ensureRunning() {
    if (isReducedMotion) {
      drawFrame(0);
      return;
    }
    if (!state.rafId && !state.isHidden && state.isInView) {
      state.lastTs = 0;
      state.rafId = requestAnimationFrame(tick);
    }
  }

  function stopLoop() {
    if (state.rafId) {
      cancelAnimationFrame(state.rafId);
      state.rafId = null;
    }
  }

  document.addEventListener("visibilitychange", function () {
    state.isHidden = document.hidden;
    if (state.isHidden) stopLoop();
    else ensureRunning();
  });

  if ("IntersectionObserver" in window) {
    var obs = new IntersectionObserver(function (entries) {
      state.isInView = entries[0] ? entries[0].isIntersecting : true;
      if (state.isInView) ensureRunning();
      else stopLoop();
    });
    obs.observe(canvas);
  }

  if (reducedMotionQuery && reducedMotionQuery.addEventListener) {
    reducedMotionQuery.addEventListener("change", function (e) {
      isReducedMotion = e.matches;
      if (isReducedMotion) {
        stopLoop();
        drawFrame(0);
      } else {
        ensureRunning();
      }
    });
  }

  window.addEventListener("lc-theme-change", function () {
    if (isReducedMotion) drawFrame(0);
  });

  window.addEventListener("resize", resize, { passive: true });
  resize();
  ensureRunning();

  // Public voice-reactive API consumed by home.js and waveform.js
  window.LanguageCoachBg = {
    setEnergy: function (val) {
      state.targetEnergy = Math.max(0, Math.min(1, Number(val) || 0));
    },
    setCalm: function (calm) {
      state.calmMode = Boolean(calm);
    },
    pulse: function () {
      state.smoothEnergy = Math.max(state.smoothEnergy, 0.55);
    }
  };
})();
