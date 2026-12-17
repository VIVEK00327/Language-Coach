// Live audio waveform visualizer + VAD auto-stop hook + voice-reactive background feed. OWNER: R4.

var waveformState = {
  analyser: null,
  canvas: null,
  radialBars: [],
  orbCore: null,
  animId: null,
  active: false,
  vadEngine: null,
  lastTs: 0,
  onVadUpdate: null,
  onAutoStop: null,
  autoStopFired: false
};

/**
 * Start live waveform + optional VAD frame processing.
 */
function startWaveform(analyser, canvas, volumeFill, quietWarning, orbBarsContainer, orbCore, vadOpts) {
  vadOpts = vadOpts || {};
  waveformState.analyser = analyser;
  waveformState.canvas = canvas;
  waveformState.active = true;
  waveformState._quietTimer = 0;
  waveformState._volumeFill = volumeFill;
  waveformState._quietWarning = quietWarning;
  waveformState.orbCore = orbCore || null;
  waveformState.radialBars = [];
  waveformState.vadEngine = vadOpts.vadEngine || null;
  waveformState.onVadUpdate = vadOpts.onVadUpdate || null;
  waveformState.onAutoStop = vadOpts.onAutoStop || null;
  waveformState.autoStopFired = false;
  waveformState.lastTs = performance.now();

  if (orbBarsContainer) {
    orbBarsContainer.innerHTML = "";
    var barCount = window.innerWidth < 560 ? 28 : 40;
    var radius = window.innerWidth < 560 ? 78 : 90;
    for (var i = 0; i < barCount; i++) {
      var bar = document.createElement("span");
      bar.className = "radial-bar";
      var deg = (i / barCount) * 360;
      bar.dataset.deg = String(deg);
      bar.dataset.radius = String(radius);
      bar.style.transform = "rotate(" + deg + "deg) translateY(-" + radius + "px) scaleY(0.35)";
      orbBarsContainer.appendChild(bar);
      waveformState.radialBars.push(bar);
    }
  }

  waveformState.animId = requestAnimationFrame(drawFrame);
}

function stopWaveform() {
  waveformState.active = false;
  if (waveformState.animId) {
    cancelAnimationFrame(waveformState.animId);
    waveformState.animId = null;
  }
  if (waveformState.orbCore) {
    waveformState.orbCore.style.transform = "scale(1)";
  }
  if (window.LanguageCoachBg) {
    window.LanguageCoachBg.setEnergy(0);
  }
}

function drawFrame(ts) {
  if (!waveformState.active || !waveformState.analyser || document.hidden) return;

  var now = ts || performance.now();
  var dtMs = Math.max(8, Math.min(80, now - (waveformState.lastTs || now)));
  waveformState.lastTs = now;

  var analyser = waveformState.analyser;
  var bufLen = analyser.fftSize || 2048;
  var floatData = new Float32Array(bufLen);
  if (analyser.getFloatTimeDomainData) {
    analyser.getFloatTimeDomainData(floatData);
  } else {
    var byteData = new Uint8Array(bufLen);
    analyser.getByteTimeDomainData(byteData);
    for (var k = 0; k < bufLen; k++) floatData[k] = (byteData[k] - 128) / 128;
  }

  // Exact RMS computation from normalized PCM samples
  var sum = 0;
  for (var i = 0; i < bufLen; i++) {
    var sample = floatData[i];
    sum += sample * sample;
  }
  var rms = Math.sqrt(sum / bufLen);
  var energy = Math.min(1, rms * 4.5);

  if (waveformState.vadEngine) {
    var snap = waveformState.vadEngine.update(rms, dtMs);
    if (waveformState.onVadUpdate) {
      waveformState.onVadUpdate(snap, rms);
    }
    if (snap.shouldAutoStop && !waveformState.autoStopFired) {
      waveformState.autoStopFired = true;
      if (waveformState.onAutoStop) {
        waveformState.onAutoStop(snap);
        return;
      }
    }
  }

  if (window.LanguageCoachBg) {
    window.LanguageCoachBg.setEnergy(energy);
  }

  if (waveformState.orbCore) {
    waveformState.orbCore.style.transform = "scale(" + (1 + energy * 0.14).toFixed(3) + ")";
  }

  if (waveformState._volumeFill) {
    waveformState._volumeFill.style.width = Math.min(100, Math.round(rms * 320)) + "%";
  }

  if (rms < 0.012) {
    waveformState._quietTimer += dtMs / 1000;
    if (waveformState._quietTimer > 2.5 && waveformState._quietWarning) {
      waveformState._quietWarning.classList.remove("hidden");
    }
  } else {
    waveformState._quietTimer = 0;
    if (waveformState._quietWarning) waveformState._quietWarning.classList.add("hidden");
  }

  var bars = waveformState.radialBars;
  if (bars && bars.length) {
    var step = Math.max(1, Math.floor(bufLen / bars.length));
    for (var b = 0; b < bars.length; b++) {
      var amp = Math.abs(floatData[Math.min(bufLen - 1, b * step)]);
      var scale = Math.min(1.65, 0.35 + amp * 3.2 + energy * 0.45);
      bars[b].style.transform =
        "rotate(" + bars[b].dataset.deg + "deg) translateY(-" + bars[b].dataset.radius + "px) scaleY(" + scale.toFixed(2) + ")";
      bars[b].style.opacity = Math.min(1, 0.45 + scale * 0.35).toFixed(2);
    }
  }

  var canvas = waveformState.canvas;
  if (canvas) {
    var dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    var rect = canvas.getBoundingClientRect();
    var targetW = Math.max(100, Math.floor(rect.width * dpr));
    var targetH = Math.max(40, Math.floor(rect.height * dpr));
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }

    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var w = rect.width;
    var h = rect.height;

    ctx.clearRect(0, 0, w, h);
    ctx.lineWidth = 2.2;
    var accent = getComputedStyle(document.documentElement).getPropertyValue("--accent-1").trim() || "#7c3aed";
    var cyan = getComputedStyle(document.documentElement).getPropertyValue("--accent-3").trim() || "#06b6d4";
    var grad = ctx.createLinearGradient(0, 0, w, 0);
    grad.addColorStop(0, accent);
    grad.addColorStop(1, cyan);
    ctx.strokeStyle = grad;
    ctx.beginPath();

    var drawCount = Math.min(bufLen, 256);
    var sampleStride = Math.max(1, Math.floor(bufLen / drawCount));
    var sliceW = w / drawCount;
    var x = 0;
    for (var j = 0; j < drawCount; j++) {
      var v = floatData[j * sampleStride];
      var y = (h / 2) + v * (h * 0.45);
      if (j === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
      x += sliceW;
    }
    ctx.lineTo(w, h / 2);
    ctx.stroke();
  }

  waveformState.animId = requestAnimationFrame(drawFrame);
}
