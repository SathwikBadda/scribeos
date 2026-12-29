// Recording, level meter, and playing back the exact words behind a field.
const TYPES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'];

export async function record({ onLevel, maxSeconds, onEnd }) {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw new Error('This browser cannot record. Upload a file or paste the conversation.');
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch (e) {
    throw new Error(e.name === 'NotFoundError' ? 'No microphone was found. Upload a file or paste the conversation.' : 'The microphone is blocked. Allow it in the browser, or upload or paste instead.');
  }
  const type = TYPES.find(t => MediaRecorder.isTypeSupported(t));
  const rec = new MediaRecorder(stream, { ...(type && { mimeType: type }), audioBitsPerSecond: 32000 }); // 10 minutes is about 2.4 MB
  const chunks = [], began = performance.now();
  let pausedAt = 0, paused = 0, cancelled = false;
  const seconds = () => ((pausedAt || performance.now()) - began - paused) / 1000;
  rec.ondataavailable = e => e.data.size && chunks.push(e.data);

  const ctx = new AudioContext(), meter = ctx.createAnalyser(), data = new Uint8Array(512);
  ctx.createMediaStreamSource(stream).connect(meter);
  const wake = await navigator.wakeLock?.request('screen').catch(() => null);
  const timer = setInterval(() => {
    meter.getByteTimeDomainData(data);
    onLevel(Math.min(1, Math.max(...data.map(v => Math.abs(v - 128))) / 60), seconds());
    if (seconds() >= maxSeconds) stop();
  }, 100);
  rec.onstop = () => {
    clearInterval(timer);
    stream.getTracks().forEach(t => t.stop());
    ctx.close();
    wake?.release();
    if (!cancelled) onEnd({ blob: new Blob(chunks, { type: rec.mimeType }), seconds: length });
  };
  let length = 0;
  const stop = () => { if (rec.state !== 'inactive') { length = seconds(); rec.stop(); } };
  rec.start(1000);
  return {
    stop,
    cancel: () => { cancelled = true; stop(); },
    pause: () => { if (rec.state === 'recording') { rec.pause(); pausedAt = performance.now(); return true; } rec.resume(); paused += performance.now() - pausedAt; pausedAt = 0; return false; },
  };
}

export const extension = blob => ({ 'audio/mp4': 'm4a', 'audio/ogg': 'ogg', 'audio/mpeg': 'mp3', 'audio/wav': 'wav' })[blob.type.split(';')[0]] || 'webm';

const decode = async blob => {
  const ctx = new OfflineAudioContext(1, 1, 16000);
  return ctx.decodeAudioData(await blob.arrayBuffer());
};
// Returns { blob, name, seconds }, shrinking big files to 16 kHz mono so they fit the upload limit.
export async function prepare(file, limit) {
  let buf = null;
  try { buf = await decode(file); } catch { /* the speech service may still read it */ }
  if (file.size <= limit) return { blob: file, name: file.name, seconds: buf?.duration || 0 };
  if (!buf || buf.duration * 32000 > limit) throw new Error('This file is too big. Save it as mp3 or m4a, or use a clip under 2 minutes.');
  const pcm = buf.getChannelData(0), out = new DataView(new ArrayBuffer(44 + pcm.length * 2));
  const text = (at, s) => [...s].forEach((c, i) => out.setUint8(at + i, c.charCodeAt(0)));
  text(0, 'RIFF'); out.setUint32(4, 36 + pcm.length * 2, true); text(8, 'WAVEfmt '); out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true);
  out.setUint32(24, 16000, true); out.setUint32(28, 32000, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true); text(36, 'data'); out.setUint32(40, pcm.length * 2, true);
  pcm.forEach((v, i) => out.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 32767, true));
  return { blob: new Blob([out], { type: 'audio/wav' }), name: 'visit.wav', seconds: buf.duration };
}

let player, stopAt, src;
export async function play(source, from, to) {
  if (!player || src !== source) {
    player?.pause();
    src = source;
    player = new Audio(typeof source === 'string' ? source : URL.createObjectURL(source));
    await new Promise((ok, no) => { player.onloadedmetadata = ok; player.onerror = () => no(new Error('This recording cannot be played.')); });
    if (player.duration === Infinity) { // browser recordings lack a length until read to the end
      player.currentTime = 1e7;
      await new Promise(ok => { player.ondurationchange = ok; setTimeout(ok, 1500); });
    }
    player.ontimeupdate = () => { if (player.currentTime >= stopAt) player.pause(); };
  }
  stopAt = to + 0.25;
  player.currentTime = Math.max(0, from - 0.2);
  await player.play();
}
export const quiet = () => player?.pause();
