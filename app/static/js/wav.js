// In-browser 16 kHz Mono 16-bit PCM WAV conversion + acoustic telemetry. OWNER: Role 4.
// No server-side ffmpeg needed: Web Audio AudioContext decodes and resamples in browser.

/**
 * Compute duration, peak, RMS and dBFS statistics on a 16 kHz Float32Array.
 */
function measurePcmStats(samples, sampleRate) {
  sampleRate = sampleRate || 16000;
  var n = samples ? samples.length : 0;
  if (!n) {
    return { durationSec: 0, peak: 0, peakDbfs: -100, rms: 0, rmsDbfs: -100 };
  }
  var peak = 0;
  var sumSq = 0;
  for (var i = 0; i < n; i++) {
    var s = samples[i];
    var a = s < 0 ? -s : s;
    if (a > peak) peak = a;
    sumSq += s * s;
  }
  var rms = Math.sqrt(sumSq / n);
  var peakDbfs = 20 * Math.log(Math.max(1e-5, peak)) / Math.LN10;
  var rmsDbfs = 20 * Math.log(Math.max(1e-5, rms)) / Math.LN10;
  return {
    durationSec: Number((n / sampleRate).toFixed(2)),
    peak: Number(peak.toFixed(4)),
    peakDbfs: Number(peakDbfs.toFixed(1)),
    rms: Number(rms.toFixed(4)),
    rmsDbfs: Number(rmsDbfs.toFixed(1))
  };
}

/**
 * Convert an arbitrary audio blob (webm, ogg, mp4, etc.) to 16 kHz mono 16-bit PCM WAV.
 * Ignores at least the first 150 ms (button click noise) and preserves pre-roll before speech.
 * Returns { wavBlob, durationSec, peak, peakDbfs, rms, rmsDbfs }.
 */
async function convertTo16kHzMonoWavDetailed(blob, options) {
  options = options || {};
  var arrayBuffer = await blob.arrayBuffer();
  var AudioCtx = window.AudioContext || window.webkitAudioContext;
  var ctx = new AudioCtx();

  var decoded = await ctx.decodeAudioData(arrayBuffer);
  var targetSR = 16000;

  // Always strip at least the initial 150 ms mechanical tap/button click transient
  var minSkipSec = 0.150;
  var requestedSkipSec = typeof options.trimBeforeSec === "number" ? options.trimBeforeSec : minSkipSec;
  var startOffset = Math.max(minSkipSec, requestedSkipSec);

  // Guard: never slice away too much if the clip itself is short
  if (decoded.duration <= startOffset + 0.250) {
    startOffset = decoded.duration > 0.40 ? minSkipSec : 0.0;
  }

  var targetDuration = Math.max(0.05, decoded.duration - startOffset);
  var targetFrames = Math.max(1, Math.ceil(targetDuration * targetSR));
  var offline = new OfflineAudioContext(1, targetFrames, targetSR);

  var src = offline.createBufferSource();
  src.buffer = decoded;
  // OfflineAudioContext(1, ...) automatically mixes multi-channel stereo down to mono
  src.connect(offline.destination);
  src.start(0, startOffset);

  var rendered = await offline.startRendering();
  await ctx.close();

  var ch = rendered.getChannelData(0);
  var stats = measurePcmStats(ch, targetSR);
  var n = ch.length;
  var buf = new ArrayBuffer(44 + n * 2);
  var v = new DataView(buf);

  function w(off, str) {
    for (var i = 0; i < str.length; i++) v.setUint8(off + i, str.charCodeAt(i));
  }

  // RIFF header
  w(0, "RIFF");
  v.setUint32(4, 36 + n * 2, true);
  w(8, "WAVE");

  // "fmt " chunk
  w(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);          // Format: 1 = uncompressed PCM
  v.setUint16(22, 1, true);          // Channels: 1 = Mono
  v.setUint32(24, targetSR, true);   // SampleRate: 16000 Hz
  v.setUint32(28, targetSR * 2, true); // ByteRate: 32000 B/s
  v.setUint16(32, 2, true);          // BlockAlign: 2 bytes
  v.setUint16(34, 16, true);         // BitsPerSample: 16

  // "data" chunk
  w(36, "data");
  v.setUint32(40, n * 2, true);

  // PCM 16-bit signed encoding with [-1.0, 1.0] hard clamping
  var off = 44;
  for (var i = 0; i < n; i++) {
    var s = Math.max(-1.0, Math.min(1.0, ch[i]));
    v.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
    off += 2;
  }

  var wavBlob = new Blob([v], { type: "audio/wav" });
  return {
    wavBlob: wavBlob,
    durationSec: stats.durationSec,
    peak: stats.peak,
    peakDbfs: stats.peakDbfs,
    rms: stats.rms,
    rmsDbfs: stats.rmsDbfs
  };
}

/**
 * Backward-compatible helper returning only the WAV Blob.
 */
async function convertTo16kHzMonoWav(blob, options) {
  var detail = await convertTo16kHzMonoWavDetailed(blob, options);
  return detail.wavBlob;
}
