// Practice studio logic: Mic setup/test, VAD auto-stop, WAV playback, fast /api/transcribe + /api/assess. OWNER: R4.
// Depends on: vad.js (LanguageCoachVAD), wav.js (convertTo16kHzMonoWavDetailed), waveform.js (startWaveform, stopWaveform)

(function () {
  var VAD = window.LanguageCoachVAD || {};
  var VAD_CONFIG = VAD.VAD_CONFIG || {
    HARD_LIMIT_MS: 15000,
    PRE_ROLL_MS: 300,
    WORD_SILENCE_TIMEOUT_MS: 1000,
    SENTENCE_SILENCE_TIMEOUT_MS: 1600
  };

  var DOM = {
    langSel: document.getElementById("language"),
    wordSel: document.getElementById("word"),
    accentSel: document.getElementById("accent-select"),
    targetDisplay: document.getElementById("target-display"),
    targetHint: document.getElementById("target-hint"),
    voiceNotice: document.getElementById("voice-notice"),
    listenBtn: document.getElementById("listen"),
    recordBtn: document.getElementById("record"),
    stopBtn: document.getElementById("stop"),
    tryAgainBtn: document.getElementById("try-again"),
    stateReady: document.getElementById("state-ready"),
    stateListening: document.getElementById("state-listening"),
    stateChecking: document.getElementById("state-checking"),
    stateResult: document.getElementById("state-result"),
    speechIndicator: document.getElementById("speech-indicator"),
    speechStatusLabel: document.getElementById("speech-status-label"),
    timerText: document.getElementById("timer-text"),
    timerCapLabel: document.getElementById("timer-cap-label"),
    timerRingFill: document.getElementById("timer-ring-fill"),
    waveformCanvas: document.getElementById("waveform-canvas"),
    orbBars: document.getElementById("orb-bars"),
    orbLiveCore: document.getElementById("orb-live-core"),
    volumeFill: document.getElementById("volume-fill"),
    quietWarning: document.getElementById("quiet-warning"),
    checkingTitle: document.getElementById("checking-title"),
    checkingSub: document.getElementById("checking-sub"),
    scoreNumber: document.getElementById("score-number"),
    scoreRingFill: document.getElementById("score-ring-fill"),
    scoreVerdict: document.getElementById("score-verdict"),
    wordsContainer: document.getElementById("words-cards-container"),
    feedbackList: document.getElementById("feedback-list"),
    timingDisplay: document.getElementById("timing-display"),
    errorBanner: document.getElementById("error-banner"),
    errorTitle: document.getElementById("error-title"),
    errorDesc: document.getElementById("error-desc"),
    errorClose: document.getElementById("error-close"),
    historyTable: document.getElementById("history-table"),
    historyTbody: document.getElementById("history-tbody"),
    historyEmpty: document.getElementById("history-empty"),
    statusDiv: document.getElementById("status"),
    resultPre: document.getElementById("result"),
    // Part 1 & 2 Mic Setup & Playback
    micPanelToggle: document.getElementById("mic-panel-toggle"),
    micPanelBody: document.getElementById("mic-panel-body"),
    micReadyBadge: document.getElementById("mic-ready-badge"),
    micDeviceSel: document.getElementById("mic-device"),
    micTestBtn: document.getElementById("mic-test-btn"),
    micTestStepLabel: document.getElementById("mic-test-step-label"),
    micTestLevel: document.getElementById("mic-test-level"),
    micTestDb: document.getElementById("mic-test-db"),
    micTestResult: document.getElementById("mic-test-result"),
    micTestVerdict: document.getElementById("mic-test-verdict"),
    micTestMsg: document.getElementById("mic-test-msg"),
    toggleAutoStop: document.getElementById("toggle-autostop"),
    toggleRawAudio: document.getElementById("toggle-raw-audio"),
    micDebugSettings: document.getElementById("mic-debug-settings"),
    wavPlaybackBox: document.getElementById("wav-playback-box"),
    playSentWavBtn: document.getElementById("play-sent-wav"),
    sentWavStats: document.getElementById("sent-wav-stats"),
    sentWavAudio: document.getElementById("sent-wav-audio"),
    heardPreview: document.getElementById("heard-preview"),
    heardTextVal: document.getElementById("heard-text-value")
  };

  if (!DOM.langSel) return;

  var VOICE_LANGS = { english: "en-US", hindi: "hi-IN", sanskrit: "hi-IN", french: "fr-FR" };
  var ACCENT_LABELS = {
    standard: "Standard (strict)",
    lenient: "Lenient",
    indian_english: "Indian English accepted"
  };
  var langMetaMap = {};
  var wordItemMap = {};
  var MAX_REC_SEC = VAD_CONFIG.HARD_LIMIT_MS / 1000.0;
  var TIMER_C = 188.5;
  var SCORE_C = 314.15;

  var AppState = { READY: "ready", LISTENING: "listening", CHECKING: "checking", RESULT: "result" };
  var current = AppState.READY;
  var calibratedFloorRms = null;
  var lastWavObjectUrl = null;
  var lastSpeechStartMs = null;

  /* ---- Saved Preferences (localStorage) ---- */
  function readPref(key, fallback) {
    try {
      var v = localStorage.getItem(key);
      return v !== null ? v : fallback;
    } catch (e) { return fallback; }
  }
  function savePref(key, val) {
    try { localStorage.setItem(key, val); } catch (e) { /* private mode */ }
  }

  var savedFloor = parseFloat(readPref("lc-noise-floor-rms", ""));
  if (!isNaN(savedFloor) && savedFloor > 0) calibratedFloorRms = savedFloor;

  if (DOM.toggleAutoStop) {
    DOM.toggleAutoStop.checked = readPref("lc-autostop", "1") !== "0";
    DOM.toggleAutoStop.addEventListener("change", function () {
      savePref("lc-autostop", DOM.toggleAutoStop.checked ? "1" : "0");
    });
  }
  if (DOM.toggleRawAudio) {
    DOM.toggleRawAudio.checked = readPref("lc-disable-audio-proc", "0") === "1";
    DOM.toggleRawAudio.addEventListener("change", function () {
      savePref("lc-disable-audio-proc", DOM.toggleRawAudio.checked ? "1" : "0");
    });
  }
  if (DOM.accentSel) {
    var savedAccent = readPref("lc-accent-mode", "standard");
    if (["standard", "lenient", "indian_english"].indexOf(savedAccent) >= 0) DOM.accentSel.value = savedAccent;
    DOM.accentSel.addEventListener("change", function () {
      savePref("lc-accent-mode", DOM.accentSel.value);
    });
  }

  /* ---- Mic Panel Toggle & Device Enumeration ---- */
  if (DOM.micPanelToggle && DOM.micPanelBody) {
    DOM.micPanelToggle.addEventListener("click", function () {
      var opening = DOM.micPanelBody.classList.contains("hidden");
      DOM.micPanelBody.classList.toggle("hidden", !opening);
      DOM.micPanelToggle.setAttribute("aria-expanded", String(opening));
      if (opening) refreshMicDevices();
    });
  }

  async function refreshMicDevices() {
    if (!DOM.micDeviceSel || !navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return;
    try {
      var devices = await navigator.mediaDevices.enumerateDevices();
      var inputs = devices.filter(function (d) { return d.kind === "audioinput"; });
      var savedId = readPref("lc-mic-device", "");
      var html = '<option value="">Default system microphone</option>';
      inputs.forEach(function (d, idx) {
        var label = d.label || ("Microphone " + (idx + 1));
        var selected = (d.deviceId && d.deviceId === savedId) ? " selected" : "";
        html += '<option value="' + d.deviceId + '"' + selected + ">" + label + "</option>";
      });
      DOM.micDeviceSel.innerHTML = html;
    } catch (e) { /* ignored before permission */ }
  }

  if (DOM.micDeviceSel) {
    DOM.micDeviceSel.addEventListener("change", function () {
      savePref("lc-mic-device", DOM.micDeviceSel.value);
    });
    refreshMicDevices();
  }

  function logAppliedMicSettings(stream) {
    if (!stream) return;
    var tracks = stream.getAudioTracks();
    if (!tracks || !tracks.length || !tracks[0].getSettings) return;
    var s = tracks[0].getSettings();
    console.info("[LanguageCoach] Applied mic track settings:", s);
    if (DOM.micDebugSettings) {
      DOM.micDebugSettings.textContent =
        "Applied settings -> sampleRate: " + (s.sampleRate || "?") + " Hz" +
        ", channels: " + (s.channelCount || "?") +
        ", echoCancellation: " + String(s.echoCancellation) +
        ", noiseSuppression: " + String(s.noiseSuppression) +
        ", autoGainControl: " + String(s.autoGainControl);
    }
  }

  /* ---- 2-Step Guided Microphone Test ---- */
  var micTesting = false;
  if (DOM.micTestBtn) {
    DOM.micTestBtn.addEventListener("click", runMicTest);
  }

  async function runMicTest() {
    if (micTesting || current !== AppState.READY) return;
    micTesting = true;
    DOM.micTestBtn.disabled = true;
    if (DOM.micTestResult) DOM.micTestResult.classList.add("hidden");

    var testStream = null, testCtx = null, raf = null;
    try {
      var deviceId = DOM.micDeviceSel ? DOM.micDeviceSel.value : "";
      var disableProc = DOM.toggleRawAudio ? DOM.toggleRawAudio.checked : false;
      var constraints = VAD.getMicConstraints ? VAD.getMicConstraints(deviceId, disableProc) : { audio: true };
      testStream = await navigator.mediaDevices.getUserMedia(constraints);
      logAppliedMicSettings(testStream);
      refreshMicDevices();

      var AC = window.AudioContext || window.webkitAudioContext;
      testCtx = new AC();
      var src = testCtx.createMediaStreamSource(testStream);
      var an = testCtx.createAnalyser();
      an.fftSize = 1024;
      src.connect(an);

      var phase = "silence"; // "silence" (3s) -> "speech" (3.5s)
      var silenceRmsList = [];
      var speechRmsList = [];
      var speechPeakLinear = 0;

      function samplePhase(durationMs, onTick) {
        return new Promise(function (resolve) {
          var t0 = performance.now();
          var buf = new Float32Array(an.fftSize);
          function loop() {
            if (an.getFloatTimeDomainData) an.getFloatTimeDomainData(buf);
            else {
              var b = new Uint8Array(buf.length);
              an.getByteTimeDomainData(b);
              for (var k = 0; k < b.length; k++) buf[k] = (b[k] - 128) / 128;
            }
            var rms = VAD.computeRms ? VAD.computeRms(buf) : 0;
            var peak = 0;
            for (var i = 0; i < buf.length; i++) {
              var a = Math.abs(buf[i]);
              if (a > peak) peak = a;
            }
            var dbfs = VAD.toDbfs ? VAD.toDbfs(rms) : -60;
            if (DOM.micTestLevel) DOM.micTestLevel.style.width = Math.min(100, Math.round(rms * 350)) + "%";
            if (DOM.micTestDb) DOM.micTestDb.textContent = dbfs.toFixed(1) + " dBFS";
            onTick(rms, peak, performance.now() - t0);
            if (performance.now() - t0 < durationMs) {
              raf = requestAnimationFrame(loop);
            } else {
              resolve();
            }
          }
          raf = requestAnimationFrame(loop);
        });
      }

      if (DOM.micTestStepLabel) DOM.micTestStepLabel.textContent = "Step 1/2: Stay silent for 3s (measuring room noise)...";
      await samplePhase(3000, function (rms) {
        silenceRmsList.push(rms);
      });

      if (DOM.micTestStepLabel) DOM.micTestStepLabel.textContent = "Step 2/2: Say 'testing one two three' clearly...";
      await samplePhase(3500, function (rms, peak) {
        speechRmsList.push(rms);
        if (peak > speechPeakLinear) speechPeakLinear = peak;
      });

      // Compute median/mean floor and upper speech energy (top 30% frames)
      silenceRmsList.sort(function (a, b) { return a - b; });
      var floorRms = silenceRmsList.length ? silenceRmsList[Math.floor(silenceRmsList.length * 0.5)] : 0.008;
      calibratedFloorRms = floorRms;
      savePref("lc-noise-floor-rms", String(floorRms));

      speechRmsList.sort(function (a, b) { return a - b; });
      var topStart = Math.floor(speechRmsList.length * 0.65);
      var speechSlice = speechRmsList.slice(topStart);
      var speechAvgRms = speechSlice.length
        ? speechSlice.reduce(function (a, b) { return a + b; }, 0) / speechSlice.length
        : 0.001;

      var floorDb = VAD.toDbfs ? VAD.toDbfs(floorRms) : -50;
      var speechPeakDb = VAD.toDbfs ? VAD.toDbfs(speechPeakLinear) : -30;
      var speechRmsDb = VAD.toDbfs ? VAD.toDbfs(speechAvgRms) : -35;
      var res = VAD.classifyMicTest(floorDb, speechPeakDb, speechRmsDb);

      if (DOM.micTestResult && DOM.micTestVerdict && DOM.micTestMsg) {
        DOM.micTestResult.classList.remove("hidden", "verdict-good", "verdict-warn", "verdict-bad");
        DOM.micTestResult.classList.add(res.status === "good" ? "verdict-good" : (res.status === "too_noisy" ? "verdict-warn" : "verdict-bad"));
        DOM.micTestVerdict.textContent = res.verdict + ": ";
        DOM.micTestMsg.textContent = res.message;
      }
      if (DOM.micReadyBadge) {
        DOM.micReadyBadge.textContent = res.verdict;
        DOM.micReadyBadge.className = "mic-status-tag tag-" + res.status;
      }
      if (DOM.micTestStepLabel) DOM.micTestStepLabel.textContent = "Live Input";
    } catch (err) {
      showError("Microphone Test Failed", err.message || "Could not test microphone.");
    } finally {
      if (raf) cancelAnimationFrame(raf);
      if (testStream) testStream.getTracks().forEach(function (t) { t.stop(); });
      if (testCtx && testCtx.state !== "closed") testCtx.close().catch(function () {});
      DOM.micTestBtn.disabled = false;
      micTesting = false;
    }
  }

  /* ---- State Machine ---- */
  function setState(s) {
    current = s;
    DOM.stateReady.classList.toggle("hidden", s !== AppState.READY);
    DOM.stateListening.classList.toggle("hidden", s !== AppState.LISTENING);
    DOM.stateChecking.classList.toggle("hidden", s !== AppState.CHECKING);
    DOM.stateResult.classList.toggle("hidden", s !== AppState.RESULT);
    var busy = (s === AppState.LISTENING || s === AppState.CHECKING);
    DOM.langSel.disabled = busy;
    DOM.wordSel.disabled = busy;
    if (DOM.accentSel) DOM.accentSel.disabled = busy;
    if (DOM.listenBtn) DOM.listenBtn.disabled = busy;

    if (window.LanguageCoachBg) {
      if (s !== AppState.LISTENING) window.LanguageCoachBg.setEnergy(0);
      if (s === AppState.RESULT) window.LanguageCoachBg.pulse();
    }
  }

  function showError(title, msg) {
    if (DOM.errorTitle && DOM.errorDesc && DOM.errorBanner) {
      DOM.errorTitle.textContent = title;
      DOM.errorDesc.textContent = msg;
      DOM.errorBanner.classList.remove("hidden");
    }
    if (DOM.statusDiv) DOM.statusDiv.textContent = "Error: " + title + " - " + msg;
  }
  function clearError() { if (DOM.errorBanner) DOM.errorBanner.classList.add("hidden"); }
  if (DOM.errorClose) DOM.errorClose.addEventListener("click", clearError);

  /* ---- Content Loading (Registry Driven) ---- */
  function syncAccentOptions(lang) {
    if (!DOM.accentSel) return;
    var meta = langMetaMap[lang];
    var modes = (meta && meta.accent_modes) ? meta.accent_modes : ["standard"];
    var savedAccent = readPref("lc-accent-" + lang, modes[0]);
    DOM.accentSel.innerHTML = modes.map(function (m) {
      var label = ACCENT_LABELS[m] || m;
      return '<option value="' + m + '">' + label + "</option>";
    }).join("");
    if (modes.indexOf(savedAccent) >= 0) DOM.accentSel.value = savedAccent;
  }

  async function loadLanguages() {
    try {
      var res = await fetch("/api/languages/meta");
      if (res.ok) {
        var metaList = await res.json();
        metaList.forEach(function (m) {
          langMetaMap[m.key] = m;
          VOICE_LANGS[m.key] = m.speech_synthesis_locale || "en-US";
        });
        DOM.langSel.innerHTML = metaList.map(function (m) {
          return '<option value="' + m.key + '">' + m.display_name + " (" + m.native_name + ")</option>";
        }).join("");
      } else {
        var fallbackRes = await fetch("/api/languages");
        if (!fallbackRes.ok) throw new Error("Could not load languages list");
        var langs = await fallbackRes.json();
        DOM.langSel.innerHTML = langs.map(function (l) {
          return '<option value="' + l + '">' + l.charAt(0).toUpperCase() + l.slice(1) + "</option>";
        }).join("");
      }
      var urlP = new URLSearchParams(window.location.search);
      var reqL = urlP.get("lang");
      if (reqL) {
        var opt = DOM.langSel.querySelector('option[value="' + reqL.toLowerCase() + '"]');
        if (opt) DOM.langSel.value = reqL.toLowerCase();
      }
      syncAccentOptions(DOM.langSel.value);
      await loadWords();
    } catch (err) {
      showError("Network Error", "Failed to load languages: " + err.message);
    }
  }

  async function loadWords() {
    try {
      var lang = DOM.langSel.value;
      syncAccentOptions(lang);
      var res = await fetch("/api/content/" + lang);
      if (!res.ok) throw new Error("Could not load words for " + lang);
      var data = await res.json();
      var items = Object.values(data.levels || {}).flat();
      wordItemMap = {};
      DOM.wordSel.innerHTML = items.map(function (i) {
        wordItemMap[i.text] = i;
        return '<option value="' + i.text + '">' + i.text + "</option>";
      }).join("");
      updateTarget();
    } catch (err) {
      showError("Content Error", "Failed to load word curriculum: " + err.message);
    }
  }

  function updateTarget() {
    if (!DOM.targetDisplay) return;
    var text = DOM.wordSel.value || "—";
    var lang = DOM.langSel.value;
    var meta = langMetaMap[lang] || {};
    DOM.targetDisplay.textContent = text;
    DOM.targetDisplay.classList.toggle("devanagari", meta.script === "Devanagari" || lang === "hindi" || lang === "sanskrit");

    if (DOM.targetHint) {
      var item = wordItemMap[text] || {};
      var parts = [];
      if (item.transliteration) parts.push(item.transliteration);
      if (item.ipa) parts.push(item.ipa);
      if (parts.length) {
        DOM.targetHint.textContent = parts.join("  •  ");
        DOM.targetHint.classList.remove("hidden");
      } else {
        DOM.targetHint.classList.add("hidden");
      }
    }
    if (DOM.voiceNotice) DOM.voiceNotice.classList.add("hidden");
  }

  DOM.langSel.addEventListener("change", loadWords);
  DOM.wordSel.addEventListener("change", updateTarget);
  if (DOM.accentSel) {
    DOM.accentSel.addEventListener("change", function () {
      savePref("lc-accent-" + DOM.langSel.value, DOM.accentSel.value);
    });
  }

  /* ---- Speech Synthesis with Registry Voice Availability Check ---- */
  if (DOM.listenBtn) {
    DOM.listenBtn.addEventListener("click", function () {
      var text = DOM.wordSel.value;
      if (!text || !("speechSynthesis" in window)) {
        if (DOM.voiceNotice) {
          DOM.voiceNotice.textContent = "Speech synthesis is unavailable in this browser.";
          DOM.voiceNotice.classList.remove("hidden");
        }
        return;
      }
      var lang = DOM.langSel.value;
      var meta = langMetaMap[lang] || {};
      var targetLocale = meta.speech_synthesis_locale || VOICE_LANGS[lang] || "en-US";
      var prefix = targetLocale.split("-")[0].toLowerCase();

      var voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
      var hasMatch = voices.some(function (v) {
        return v.lang && v.lang.toLowerCase().indexOf(prefix) === 0;
      });

      if (DOM.voiceNotice) {
        if (meta.speech_synthesis_note) {
          DOM.voiceNotice.textContent = meta.speech_synthesis_note;
          DOM.voiceNotice.classList.remove("hidden");
        } else if (voices.length > 0 && !hasMatch) {
          DOM.voiceNotice.textContent = "No native '" + targetLocale + "' voice installed in this browser; fallback audio may sound accented.";
          DOM.voiceNotice.classList.remove("hidden");
        } else {
          DOM.voiceNotice.classList.add("hidden");
        }
      }

      window.speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(text);
      u.lang = targetLocale;
      u.onstart = function () { DOM.listenBtn.classList.add("playing"); };
      u.onend = function () { DOM.listenBtn.classList.remove("playing"); };
      u.onerror = function (e) { DOM.listenBtn.classList.remove("playing"); showError("Playback Error", e.error); };
      window.speechSynthesis.speak(u);
    });
  }

  /* ---- Play Back Exact Uploaded WAV ---- */
  if (DOM.playSentWavBtn && DOM.sentWavAudio) {
    DOM.playSentWavBtn.addEventListener("click", function () {
      if (!DOM.sentWavAudio.src) return;
      DOM.sentWavAudio.currentTime = 0;
      DOM.sentWavAudio.play().catch(function () {});
    });
  }

  function showSentWavPlayback(wavDetail) {
    if (!DOM.wavPlaybackBox || !wavDetail || !wavDetail.wavBlob) return;
    if (lastWavObjectUrl) URL.revokeObjectURL(lastWavObjectUrl);
    lastWavObjectUrl = URL.createObjectURL(wavDetail.wavBlob);
    if (DOM.sentWavAudio) DOM.sentWavAudio.src = lastWavObjectUrl;
    if (DOM.sentWavStats) {
      DOM.sentWavStats.textContent =
        "Sent WAV — Duration: " + wavDetail.durationSec + "s" +
        " | Peak: " + wavDetail.peakDbfs + " dBFS" +
        " | RMS: " + wavDetail.rmsDbfs + " dBFS";
    }
    DOM.wavPlaybackBox.classList.remove("hidden");
  }

  /* ---- Recording + VAD Auto-Stop ---- */
  var mediaStream = null, mediaRecorder = null, recordedChunks = [];
  var audioCtx = null, analyser = null;
  var recStart = 0, timerIv = null, checkTimerId = null;

  async function startRecording() {
    clearError();
    if (DOM.heardPreview) DOM.heardPreview.classList.add("hidden");
    recordedChunks = [];
    lastSpeechStartMs = null;

    try {
      var deviceId = DOM.micDeviceSel ? DOM.micDeviceSel.value : "";
      var disableProc = DOM.toggleRawAudio ? DOM.toggleRawAudio.checked : false;
      var constraints = VAD.getMicConstraints ? VAD.getMicConstraints(deviceId, disableProc) : { audio: true };
      mediaStream = await navigator.mediaDevices.getUserMedia(constraints);
      logAppliedMicSettings(mediaStream);
      refreshMicDevices();
    } catch (err) {
      if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
        showError("Microphone Access Denied", "Permission was blocked. Click the lock icon in your browser address bar to allow microphone access.");
      } else {
        showError("Microphone Error", "Unable to access microphone: " + err.message);
      }
      return;
    }

    var AC = window.AudioContext || window.webkitAudioContext;
    audioCtx = new AC();
    var src = audioCtx.createMediaStreamSource(mediaStream);
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 1024;
    src.connect(analyser);

    mediaRecorder = new MediaRecorder(mediaStream);
    mediaRecorder.ondataavailable = function (e) { if (e.data && e.data.size > 0) recordedChunks.push(e.data); };
    mediaRecorder.onstop = handleDone;
    mediaRecorder.start(100); // 100ms chunks so trailing frames flush cleanly

    setState(AppState.LISTENING);
    recStart = performance.now();
    if (DOM.quietWarning) DOM.quietWarning.classList.add("hidden");

    // Reset speech status pill
    if (DOM.speechIndicator) DOM.speechIndicator.classList.remove("speech-detected");
    if (DOM.speechStatusLabel) DOM.speechStatusLabel.textContent = "Listening...";

    var phrase = (DOM.wordSel.value || "").trim();
    var isSentence = phrase.split(/\s+/).length > 1;
    var autoStopOn = DOM.toggleAutoStop ? DOM.toggleAutoStop.checked : true;

    var vadEngine = VAD.createVadEngine
      ? VAD.createVadEngine({
          isSentence: isSentence,
          autoStopEnabled: autoStopOn,
          initialNoiseFloorRms: calibratedFloorRms
        })
      : null;

    startWaveform(analyser, DOM.waveformCanvas, DOM.volumeFill, DOM.quietWarning, DOM.orbBars, DOM.orbLiveCore, {
      vadEngine: vadEngine,
      onVadUpdate: function (snap) {
        if (snap.speechDetected) {
          lastSpeechStartMs = snap.speechStartMs;
          if (DOM.speechIndicator) DOM.speechIndicator.classList.add("speech-detected");
          if (DOM.speechStatusLabel) {
            if (snap.silenceProgress > 0.05 && autoStopOn) {
              var rem = Math.max(0, (snap.silenceTimeoutMs - snap.silenceAfterSpeechMs) / 1000);
              DOM.speechStatusLabel.textContent = "Speech detected — stopping in " + rem.toFixed(1) + "s";
            } else {
              DOM.speechStatusLabel.textContent = "Speech detected";
            }
          }
          // Drive timer ring by post-speech silence countdown when auto-stop is active
          if (autoStopOn && DOM.timerRingFill && snap.silenceProgress > 0) {
            DOM.timerRingFill.style.strokeDashoffset = TIMER_C * (1 - snap.silenceProgress);
          }
        }
      },
      onAutoStop: function () {
        stopRecording();
      }
    });

    startTimer(autoStopOn);
  }

  function startTimer(autoStopOn) {
    updateTimerUI(0, autoStopOn);
    timerIv = setInterval(function () {
      var el = (performance.now() - recStart) / 1000;
      updateTimerUI(el, autoStopOn);
      if (el >= MAX_REC_SEC) stopRecording();
    }, 100);
  }

  function updateTimerUI(sec, autoStopOn) {
    if (!DOM.timerText || !DOM.timerRingFill) return;
    var c = Math.min(sec, MAX_REC_SEC);
    DOM.timerText.textContent = Math.floor(c / 60) + ":" + (Math.floor(c % 60) + "").padStart(2, "0");
    if (!autoStopOn || lastSpeechStartMs === null) {
      DOM.timerRingFill.style.strokeDashoffset = TIMER_C * (1 - c / MAX_REC_SEC);
    }
  }

  function stopRecording() {
    if (timerIv) { clearInterval(timerIv); timerIv = null; }
    stopWaveform();
    if (mediaRecorder && mediaRecorder.state !== "inactive") {
      try { mediaRecorder.requestData(); } catch (e) { /* ignore if unsupported */ }
      mediaRecorder.stop();
    }
  }

  DOM.recordBtn.addEventListener("click", startRecording);
  if (DOM.stopBtn) DOM.stopBtn.addEventListener("click", stopRecording);

  /* ---- Post-Recording: Convert + Fast Transcribe + Full Assess ---- */
  async function handleDone() {
    if (mediaStream) { mediaStream.getTracks().forEach(function (t) { t.stop(); }); mediaStream = null; }
    if (audioCtx && audioCtx.state !== "closed") { await audioCtx.close(); audioCtx = null; }

    if (recordedChunks.length === 0) {
      showError("Recording Empty", "No audio was captured. Please speak into your microphone and try again.");
      setState(AppState.READY);
      return;
    }

    setState(AppState.CHECKING);
    if (DOM.checkingTitle) DOM.checkingTitle.textContent = "Checking your pronunciation...";
    if (DOM.checkingSub) DOM.checkingSub.textContent = "Listening for spoken words first...";
    checkTimerId = setTimeout(function () {
      if (current === AppState.CHECKING) {
        if (DOM.checkingTitle) DOM.checkingTitle.textContent = "Analyzing acoustic alignment...";
        if (DOM.checkingSub) DOM.checkingSub.textContent = "First run loads neural speech models into CPU RAM; subsequent checks run much faster.";
      }
    }, 6000);

    try {
      var raw = new Blob(recordedChunks, { type: (mediaRecorder && mediaRecorder.mimeType) || "audio/webm" });
      // Preserve 300 ms pre-roll before detected speech onset while skipping initial button-click artifact
      var trimBeforeSec = 0.150;
      if (lastSpeechStartMs !== null && lastSpeechStartMs > VAD_CONFIG.PRE_ROLL_MS + 150) {
        trimBeforeSec = (lastSpeechStartMs - VAD_CONFIG.PRE_ROLL_MS) / 1000.0;
      }

      var wavDetail = await convertTo16kHzMonoWavDetailed(raw, { trimBeforeSec: trimBeforeSec });
      showSentWavPlayback(wavDetail);

      var fdFast = new FormData();
      fdFast.append("audio", wavDetail.wavBlob, "recording.wav");
      fdFast.append("language", DOM.langSel.value);
      fdFast.append("text", DOM.wordSel.value);

      var fdFull = new FormData();
      fdFull.append("audio", wavDetail.wavBlob, "recording.wav");
      fdFull.append("language", DOM.langSel.value);
      fdFull.append("text", DOM.wordSel.value);
      fdFull.append("accent", DOM.accentSel ? DOM.accentSel.value : "standard");

      // Fire /api/transcribe and /api/assess concurrently so "Heard: <text>" renders first cleanly
      var fastPromise = fetch("/api/transcribe", { method: "POST", body: fdFast })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (tj) {
          if (tj && tj.heard_text && DOM.heardPreview && DOM.heardTextVal) {
            DOM.heardTextVal.textContent = '"' + tj.heard_text + '"';
            DOM.heardPreview.classList.remove("hidden", "heard-match", "heard-diff");
            DOM.heardPreview.classList.add(tj.heard_match ? "heard-match" : "heard-diff");
          }
        })
        .catch(function () { /* non-blocking fast preview */ });

      var res = await fetch("/api/assess", { method: "POST", body: fdFull });
      var data = await res.json();
      clearTimeout(checkTimerId);
      await fastPromise;

      if (!res.ok) {
        showError("Audio Needs Re-recording", data.error || "Audio was unusable, please record again.");
        setState(AppState.READY);
        return;
      }

      renderResults(data);
      await loadHistory();
      setState(AppState.RESULT);
      if (DOM.resultPre) DOM.resultPre.textContent = JSON.stringify(data, null, 2);
      if (DOM.statusDiv) DOM.statusDiv.textContent = "Assessed: " + data.overall_score + "%";
    } catch (err) {
      clearTimeout(checkTimerId);
      showError("Processing Failed", err.message || "An unexpected error occurred while processing audio.");
      setState(AppState.READY);
    }
  }

  function animateScoreCount(targetScore) {
    if (!DOM.scoreNumber) return;
    var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced || targetScore <= 0) {
      DOM.scoreNumber.textContent = String(targetScore);
      return;
    }
    var duration = 680;
    var start = performance.now();
    function step(now) {
      var p = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - p, 3);
      DOM.scoreNumber.textContent = String(Math.round(targetScore * eased));
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  /* ---- Result Rendering (Decisive Correct/Wrong Only — No "Unsure") ---- */
  function renderResults(data) {
    if (!DOM.scoreNumber || !DOM.scoreRingFill) return;
    var score = Math.round(data.overall_score || 0);
    DOM.scoreRingFill.style.strokeDashoffset = SCORE_C;
    requestAnimationFrame(function () {
      DOM.scoreRingFill.style.strokeDashoffset = SCORE_C * (1 - score / 100);
    });
    animateScoreCount(score);

    // Heard banner update from authoritative full payload
    if (data.heard_text && DOM.heardPreview && DOM.heardTextVal) {
      DOM.heardTextVal.textContent = '"' + data.heard_text + '"';
      DOM.heardPreview.classList.remove("hidden", "heard-match", "heard-diff");
      DOM.heardPreview.classList.add(data.heard_match ? "heard-match" : "heard-diff");
    }

    var qualityEl = document.getElementById("audio-quality-badge");
    if (qualityEl && data.audio_quality) {
      var q = data.audio_quality;
      qualityEl.classList.remove("hidden", "quality-good", "quality-warn");
      qualityEl.textContent = "Audio Check: " + q.message;
      qualityEl.classList.add((q.status === "good" || q.ok) ? "quality-good" : "quality-warn");
    } else if (qualityEl) {
      qualityEl.classList.add("hidden");
    }

    var sc = document.querySelector(".score-card");
    if (sc) {
      sc.classList.remove("score-high", "score-medium", "score-low");
      if (score >= 70) { sc.classList.add("score-high"); DOM.scoreVerdict.textContent = "Great Pronunciation!"; }
      else if (score >= 40) { sc.classList.add("score-medium"); DOM.scoreVerdict.textContent = "Good Effort — Getting Closer"; }
      else { sc.classList.add("score-low"); DOM.scoreVerdict.textContent = "Needs Practice"; }
    }

    if (DOM.wordsContainer) {
      DOM.wordsContainer.innerHTML = "";
      (data.words || []).forEach(function (w) {
        var card = document.createElement("div"); card.className = "word-card";
        var hdr = document.createElement("div"); hdr.className = "word-card-header";
        var ws = Math.round(w.score || 0);
        var pc = ws >= 70 ? "pill-high" : (ws >= 40 ? "pill-medium" : "pill-low");
        hdr.innerHTML = '<span class="word-name">' + w.word + '</span><span class="word-score-pill ' + pc + '">' + ws + "%</span>";
        card.appendChild(hdr);

        var row = document.createElement("div"); row.className = "phoneme-chips-row";
        (w.phonemes || []).forEach(function (p) {
          var chip = document.createElement("span");
          if (p.correct) {
            chip.className = "phone-chip chip-correct";
            chip.textContent = "/" + p.expected + "/";
          } else if (p.expected && p.spoken) {
            chip.className = "phone-chip chip-wrong";
            chip.innerHTML = "/" + p.expected + '/ <span class="chip-arrow" aria-hidden="true">&rarr;</span> /' + p.spoken + "/";
          } else if (p.expected) {
            chip.className = "phone-chip chip-wrong";
            chip.textContent = "[missing /" + p.expected + "/]";
          } else {
            chip.className = "phone-chip chip-wrong";
            chip.textContent = "[extra /" + p.spoken + "/]";
          }
          row.appendChild(chip);
        });
        card.appendChild(row);
        DOM.wordsContainer.appendChild(card);
      });
    }

    if (DOM.feedbackList) {
      DOM.feedbackList.innerHTML = "";
      (data.feedback || ["Great pronunciation!"]).forEach(function (tip) {
        var li = document.createElement("li"); li.textContent = tip; DOM.feedbackList.appendChild(li);
      });
    }

    if (DOM.timingDisplay && data.timing) {
      var t = data.timing;
      var metaParts = [
        "Latency: " + t.total_sec + "s",
        "Prep: " + (t.audio_prep_sec || 0) + "s",
        "Ref: " + t.reference_sec + "s",
        "Recognizer: " + t.recognizer_sec + "s",
        "Scorer: " + t.scoring_sec + "s"
      ];
      if (data.accent_mode) metaParts.push("Accent: " + data.accent_mode);
      if (data.scoring_method) metaParts.push("Method: " + data.scoring_method);
      DOM.timingDisplay.textContent = metaParts.join(" | ");
    }
  }

  if (DOM.tryAgainBtn) {
    DOM.tryAgainBtn.addEventListener("click", function () {
      if (DOM.heardPreview) DOM.heardPreview.classList.add("hidden");
      setState(AppState.READY);
    });
  }

  /* ---- History ---- */
  async function loadHistory() {
    if (!DOM.historyTable || !DOM.historyTbody) return;
    try {
      var res = await fetch("/api/progress");
      if (!res.ok) return;
      var attempts = await res.json();
      if (!attempts || attempts.length === 0) {
        if (DOM.historyEmpty) DOM.historyEmpty.classList.remove("hidden");
        DOM.historyTable.classList.add("hidden");
        return;
      }
      if (DOM.historyEmpty) DOM.historyEmpty.classList.add("hidden");
      DOM.historyTable.classList.remove("hidden");
      DOM.historyTbody.innerHTML = attempts.slice(0, 10).map(function (r) {
        var s = Math.round(r.overall_score || 0);
        var bc = s >= 70 ? "badge-high" : (s >= 40 ? "badge-medium" : "badge-low");
        var d = r.created_at || "";
        if (d.length > 16) d = d.slice(5, 16).replace("T", " ");
        return '<tr><td><small class="muted-text">' + d + '</small></td><td><span class="lang-pill">' + r.language + '</span></td><td><strong>' + r.target_text + '</strong></td><td><span class="score-badge ' + bc + '">' + s + "%</span></td></tr>";
      }).join("");
    } catch (err) { console.warn("Failed to load history:", err); }
  }

  document.addEventListener("DOMContentLoaded", function () {
    loadLanguages();
    loadHistory();
    setState(AppState.READY);
  });
})();
