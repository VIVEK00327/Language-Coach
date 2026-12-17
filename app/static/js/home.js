// Home hero interactivity: voice-reactive "Try it" mic orb + animated live demo card. OWNER: R4.
(function () {
  var tryBtn = document.getElementById("hero-try-orb");
  var tryLabel = document.getElementById("hero-try-label");
  var tryCore = document.getElementById("hero-try-core");
  var tryHint = document.getElementById("hero-try-hint");
  var demoBars = document.querySelectorAll("#hero-demo-bars .demo-bar");

  if (!tryBtn) return;

  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var stream = null, audioCtx = null, analyser = null, rafId = null, idleRaf = null;
  var active = false;
  var idlePhase = 0;

  function setIdleBarHeights() {
    if (!demoBars.length || active || reduced || document.hidden) {
      idleRaf = null;
      return;
    }
    idlePhase += 0.045;
    for (var i = 0; i < demoBars.length; i++) {
      var h = 0.28 + 0.55 * Math.abs(Math.sin(idlePhase + i * 0.42));
      demoBars[i].style.setProperty("--h", h.toFixed(3));
    }
    idleRaf = requestAnimationFrame(setIdleBarHeights);
  }

  function startIdle() {
    if (!reduced && !active && !idleRaf && demoBars.length && !document.hidden) {
      idleRaf = requestAnimationFrame(setIdleBarHeights);
    }
  }

  function stopIdle() {
    if (idleRaf) {
      cancelAnimationFrame(idleRaf);
      idleRaf = null;
    }
  }

  function stopMic() {
    active = false;
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    if (stream) {
      stream.getTracks().forEach(function (t) { t.stop(); });
      stream = null;
    }
    if (audioCtx && audioCtx.state !== "closed") {
      audioCtx.close().catch(function () {});
      audioCtx = null;
    }
    analyser = null;
    tryBtn.classList.remove("active");
    tryBtn.setAttribute("aria-pressed", "false");
    if (tryLabel) tryLabel.textContent = "Try voice wave";
    if (tryCore) tryCore.style.transform = "scale(1)";
    if (window.LanguageCoachBg) window.LanguageCoachBg.setEnergy(0);
    startIdle();
  }

  function sampleVoice() {
    if (!active || !analyser || document.hidden) {
      rafId = null;
      return;
    }
    var bufLen = analyser.frequencyBinCount;
    var data = new Uint8Array(bufLen);
    analyser.getByteTimeDomainData(data);

    var sum = 0;
    for (var i = 0; i < bufLen; i++) {
      var norm = (data[i] - 128) / 128;
      sum += norm * norm;
    }
    var rms = Math.sqrt(sum / bufLen);
    var energy = Math.min(1, rms * 5.0);

    if (window.LanguageCoachBg) window.LanguageCoachBg.setEnergy(energy);
    if (tryCore) tryCore.style.transform = "scale(" + (1 + energy * 0.28).toFixed(3) + ")";

    if (demoBars.length) {
      for (var j = 0; j < demoBars.length; j++) {
        var idx = Math.min(bufLen - 1, Math.floor((j / demoBars.length) * bufLen));
        var amp = Math.min(1, 0.18 + Math.abs((data[idx] - 128) / 128) * 3.4 + energy * 0.35);
        demoBars[j].style.setProperty("--h", amp.toFixed(3));
      }
    }

    rafId = requestAnimationFrame(sampleVoice);
  }

  async function toggleMic() {
    if (active) {
      stopMic();
      if (tryHint) tryHint.textContent = "Mic released cleanly.";
      return;
    }

    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1
        }
      });
    } catch (err) {
      if (tryHint) {
        tryHint.textContent = (err.name === "NotAllowedError" || err.name === "PermissionDeniedError")
          ? "Microphone permission was denied — allow mic access to test live waves."
          : "No microphone available right now.";
      }
      return;
    }

    stopIdle();
    var AC = window.AudioContext || window.webkitAudioContext;
    audioCtx = new AC();
    var src = audioCtx.createMediaStreamSource(stream);
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 256;
    src.connect(analyser);

    active = true;
    tryBtn.classList.add("active");
    tryBtn.setAttribute("aria-pressed", "true");
    if (tryLabel) tryLabel.textContent = "Listening — click to stop";
    if (tryHint) tryHint.textContent = "Speak aloud and watch the aurora ribbons react to your voice.";
    rafId = requestAnimationFrame(sampleVoice);
  }

  tryBtn.addEventListener("click", toggleMic);
  document.addEventListener("visibilitychange", function () {
    if (document.hidden && active) stopMic();
    else if (!document.hidden && !active) startIdle();
  });
  window.addEventListener("pagehide", stopMic);

  startIdle();
})();
