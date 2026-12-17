// Client-side Voice Activity Detection (VAD), Mic Constraints & Mic-Test classifier. OWNER: R4.
// Single centralized config constants + pure unit-testable functions (browser + Node).

(function (root) {
  var VAD_CONFIG = {
    NOISE_FLOOR_WINDOW_MS: 300,      // Initial noise-floor estimation window
    DEFAULT_NOISE_FLOOR_RMS: 0.008,  // Fallback noise floor (~ -42 dBFS)
    START_MARGIN_LINEAR: 2.8,        // Start threshold multiplier above noise floor
    START_ADD_RMS: 0.014,            // Additive RMS margin above noise floor
    MIN_SPEECH_RMS: 0.022,           // Floor minimum amplitude to qualify as speech
    END_MARGIN_LINEAR: 1.7,          // Hysteresis lower multiplier for end detection
    END_ADD_RMS: 0.007,              // Additive hysteresis margin
    SPEECH_START_HOLD_MS: 100,       // Continuous active duration required to confirm speech start
    MIN_SPEECH_DURATION_MS: 300,     // Minimum total speech duration before auto-stop allowed
    PRE_ROLL_MS: 300,                // Pre-roll context preserved before speech onset (s, sh, f, th)
    WORD_SILENCE_TIMEOUT_MS: 1000,   // Post-speech silence auto-stop for single word
    SENTENCE_SILENCE_TIMEOUT_MS: 1600, // Post-speech silence auto-stop for sentence
    HARD_LIMIT_MS: 15000             // Hard recording cap (15s)
  };

  function computeRms(samples) {
    if (!samples || samples.length === 0) return 0;
    var sum = 0;
    for (var i = 0; i < samples.length; i++) {
      var v = samples[i];
      sum += v * v;
    }
    return Math.sqrt(sum / samples.length);
  }

  function toDbfs(linearVal) {
    var clamped = Math.max(1e-5, Math.abs(linearVal || 0));
    return 20 * Math.log(clamped) / Math.LN10;
  }

  function getMicConstraints(deviceId, disableProcessing) {
    var processFlag = !disableProcessing;
    var audio = {
      channelCount: { ideal: 1 },
      sampleRate: { ideal: 48000 },
      echoCancellation: processFlag,
      noiseSuppression: processFlag,
      autoGainControl: processFlag
    };
    if (deviceId) {
      audio.deviceId = { exact: deviceId };
    }
    return { audio: audio };
  }

  /**
   * Classify 2-stage Mic Test measurements into clear user-facing verdicts.
   */
  function classifyMicTest(noiseFloorDbfs, speechPeakDbfs, speechRmsDbfs) {
    var snrDb = (speechRmsDbfs || -100) - (noiseFloorDbfs || -100);

    if (speechPeakDbfs >= -0.3) {
      return {
        status: "clipping",
        verdict: "Clipping",
        snrDb: Number(snrDb.toFixed(1)),
        message: "Clipping detected (peak near 0 dBFS). Lower your Windows microphone input volume or sit slightly further back."
      };
    }

    if (speechPeakDbfs < -34 || speechRmsDbfs < -45) {
      return {
        status: "too_quiet",
        verdict: "Too quiet",
        snrDb: Number(snrDb.toFixed(1)),
        message: "Too quiet (" + speechPeakDbfs.toFixed(1) + " dBFS). In Windows: Settings -> System -> Sound -> Input -> Microphone -> raise Input volume (try 80-100%) or move closer."
      };
    }

    if (noiseFloorDbfs > -36 && snrDb < 8) {
      return {
        status: "too_noisy",
        verdict: "Too noisy",
        snrDb: Number(snrDb.toFixed(1)),
        message: "Too noisy (noise floor " + noiseFloorDbfs.toFixed(1) + " dBFS, SNR " + snrDb.toFixed(1) + " dB). Move away from fans/AC or switch to a headset mic."
      };
    }

    return {
      status: "good",
      verdict: "Good",
      snrDb: Number(snrDb.toFixed(1)),
      message: "Good signal! Noise floor " + noiseFloorDbfs.toFixed(1) + " dBFS, speech SNR +" + snrDb.toFixed(1) + " dB."
    };
  }

  /**
   * Pure stateful Voice Activity Detection (VAD) engine.
   * Usage: call engine.update(rms, dtMs) per audio frame (~16ms).
   */
  function createVadEngine(options) {
    options = options || {};
    var isSentence = Boolean(options.isSentence);
    var autoStopEnabled = options.autoStopEnabled !== false;
    var silenceTimeoutMs = isSentence
      ? VAD_CONFIG.SENTENCE_SILENCE_TIMEOUT_MS
      : VAD_CONFIG.WORD_SILENCE_TIMEOUT_MS;

    var hasSeededFloor = typeof options.initialNoiseFloorRms === "number" && options.initialNoiseFloorRms > 0;
    var noiseFloor = hasSeededFloor ? options.initialNoiseFloorRms : VAD_CONFIG.DEFAULT_NOISE_FLOOR_RMS;
    var floorSamples = [];

    var totalElapsedMs = 0;
    var holdAboveMs = 0;
    var speechDetected = false;
    var speechStartMs = null;
    var speechDurationMs = 0;
    var silenceAfterSpeechMs = 0;
    var shouldAutoStop = false;
    var stopReason = null;

    function getThresholds() {
      var startThreshold = Math.max(
        VAD_CONFIG.MIN_SPEECH_RMS,
        noiseFloor * VAD_CONFIG.START_MARGIN_LINEAR + VAD_CONFIG.START_ADD_RMS
      );
      var endThreshold = Math.max(
        VAD_CONFIG.MIN_SPEECH_RMS * 0.65,
        noiseFloor * VAD_CONFIG.END_MARGIN_LINEAR + VAD_CONFIG.END_ADD_RMS
      );
      if (endThreshold >= startThreshold) {
        endThreshold = startThreshold * 0.72;
      }
      return { startThreshold: startThreshold, endThreshold: endThreshold };
    }

    function update(rms, dtMs) {
      dtMs = Math.max(1, dtMs || 16);
      totalElapsedMs += dtMs;

      // Hard time cap (always enforced even if auto-stop is disabled)
      if (totalElapsedMs >= VAD_CONFIG.HARD_LIMIT_MS) {
        shouldAutoStop = true;
        stopReason = "hard_limit";
        return snapshot();
      }

      // Estimate baseline noise floor during initial window if not pre-calibrated
      if (!hasSeededFloor && totalElapsedMs <= VAD_CONFIG.NOISE_FLOOR_WINDOW_MS) {
        floorSamples.push(rms);
        var sum = 0;
        for (var i = 0; i < floorSamples.length; i++) sum += floorSamples[i];
        noiseFloor = Math.max(0.002, Math.min(0.05, sum / floorSamples.length));
        return snapshot();
      }

      var th = getThresholds();

      if (!speechDetected) {
        if (rms >= th.startThreshold) {
          holdAboveMs += dtMs;
          if (holdAboveMs >= VAD_CONFIG.SPEECH_START_HOLD_MS) {
            speechDetected = true;
            speechStartMs = Math.max(0, totalElapsedMs - VAD_CONFIG.SPEECH_START_HOLD_MS);
            speechDurationMs = VAD_CONFIG.SPEECH_START_HOLD_MS;
            silenceAfterSpeechMs = 0;
          }
        } else {
          holdAboveMs = 0;
          // Slowly adapt noise floor downward if room gets quieter before speech
          noiseFloor = 0.96 * noiseFloor + 0.04 * Math.min(noiseFloor * 1.25, rms);
        }
      } else {
        if (rms >= th.endThreshold) {
          speechDurationMs += dtMs;
          silenceAfterSpeechMs = 0;
        } else {
          silenceAfterSpeechMs += dtMs;
          if (
            autoStopEnabled &&
            speechDurationMs >= VAD_CONFIG.MIN_SPEECH_DURATION_MS &&
            silenceAfterSpeechMs >= silenceTimeoutMs
          ) {
            shouldAutoStop = true;
            stopReason = "silence_after_speech";
          }
        }
      }

      return snapshot();
    }

    function snapshot() {
      var th = getThresholds();
      var phase = "waiting";
      if (!hasSeededFloor && totalElapsedMs <= VAD_CONFIG.NOISE_FLOOR_WINDOW_MS) phase = "calibrating";
      else if (shouldAutoStop) phase = "ended";
      else if (speechDetected) phase = "speaking";

      var silenceProgress = 0;
      if (speechDetected && autoStopEnabled && silenceTimeoutMs > 0) {
        silenceProgress = Math.min(1, Math.max(0, silenceAfterSpeechMs / silenceTimeoutMs));
      }

      return {
        phase: phase,
        speechDetected: speechDetected,
        speechStartMs: speechStartMs,
        speechDurationMs: Math.round(speechDurationMs),
        silenceAfterSpeechMs: Math.round(silenceAfterSpeechMs),
        silenceTimeoutMs: silenceTimeoutMs,
        silenceProgress: silenceProgress,
        totalElapsedMs: Math.round(totalElapsedMs),
        shouldAutoStop: shouldAutoStop,
        stopReason: stopReason,
        noiseFloorRms: Number(noiseFloor.toFixed(5)),
        noiseFloorDbfs: Number(toDbfs(noiseFloor).toFixed(1)),
        startThreshold: Number(th.startThreshold.toFixed(5)),
        endThreshold: Number(th.endThreshold.toFixed(5))
      };
    }

    return {
      update: update,
      snapshot: snapshot
    };
  }

  var api = {
    VAD_CONFIG: VAD_CONFIG,
    computeRms: computeRms,
    toDbfs: toDbfs,
    getMicConstraints: getMicConstraints,
    classifyMicTest: classifyMicTest,
    createVadEngine: createVadEngine
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  root.LanguageCoachVAD = api;
})(typeof window !== "undefined" ? window : globalThis);
