// In-browser 16 kHz Mono 16-bit PCM WAV conversion. OWNER: Role 4.
// No server-side ffmpeg needed: browser AudioContext does all the work.

/**
 * Convert an arbitrary audio blob (webm, ogg, etc.) to a 16 kHz mono 16-bit PCM WAV blob.
 * Automatically ignores the first 150 ms of the recording to eliminate mouse/tap button click noise.
 * Correctly resamples to 16 kHz, mixes stereo down to mono, and clamps to 16-bit PCM.
 *
 * @param {Blob} blob - Raw audio blob from MediaRecorder.
 * @returns {Promise<Blob>} WAV blob ready for upload.
 */
async function convertTo16kHzMonoWav(blob) {
  var arrayBuffer = await blob.arrayBuffer();
  var AudioCtx = window.AudioContext || window.webkitAudioContext;
  var ctx = new AudioCtx();

  var decoded = await ctx.decodeAudioData(arrayBuffer);
  var targetSR = 16000;

  // Ignore first 150 ms (0.150s) to eliminate button tap / mouse click acoustic artifact
  var skipSec = 0.150;
  var targetDuration = decoded.duration;
  var startOffset = 0.0;

  if (decoded.duration > skipSec + 0.150) {
    targetDuration = decoded.duration - skipSec;
    startOffset = skipSec;
  }

  var targetFrames = Math.max(1, Math.ceil(targetDuration * targetSR));
  var offline = new OfflineAudioContext(1, targetFrames, targetSR);

  var src = offline.createBufferSource();
  src.buffer = decoded;
  // Downmix to mono: OfflineAudioContext with 1 channel automatically mixes multi-channel sources
  src.connect(offline.destination);
  src.start(0, startOffset);

  var rendered = await offline.startRendering();
  await ctx.close();

  var ch = rendered.getChannelData(0);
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
  v.setUint16(20, 1, true);   // Format: 1 = uncompressed PCM
  v.setUint16(22, 1, true);   // Channels: 1 = Mono
  v.setUint32(24, targetSR, true);
  v.setUint32(28, targetSR * 2, true); // Byte rate: 16000 * 1 * (16/8) = 32000
  v.setUint16(32, 2, true);   // Block align: 1 * 2 = 2 bytes
  v.setUint16(34, 16, true);  // Bits per sample: 16-bit

  // "data" chunk
  w(36, "data");
  v.setUint32(40, n * 2, true);

  // PCM 16-bit samples with [-1.0, 1.0] clamping to prevent overflow wrap-around
  var off = 44;
  for (var i = 0; i < n; i++) {
    var s = Math.max(-1.0, Math.min(1.0, ch[i]));
    v.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
    off += 2;
  }

  return new Blob([v], { type: "audio/wav" });
}
