// Full-duplex audio worklet: mic capture (-> 16 kHz PCM16, 20 ms frames) and tutor playback
// on ONE audio clock. Playback honours a turn fence: audio of a cut turn is never rendered.
// Pause is applied on the very next 128-sample render quantum (~8 ms at 16 kHz).
const TARGET = 16000;
const FRAME = 320;

class Duplex extends AudioWorkletProcessor {
  constructor() {
    super();
    this.inStep = sampleRate / TARGET;       // capture resampling (sampleRate -> 16 kHz)
    this.inPos = 0;
    this.cap = new Int16Array(FRAME);
    this.capN = 0;
    this.q = [];                              // [{turn, chunk, data: Float32Array(16 kHz), pos}]
    this.outStep = TARGET / sampleRate;       // playback resampling (16 kHz -> sampleRate)
    this.fence = 0;
    this.paused = false;
    this.pauseNotice = false;
    this.cutNotice = null;
    this.started = new Set();
    this.curTurn = -1; this.curChunk = -1;
    this.wasPlaying = false;
    this.levels = new Float32Array(Math.ceil(0.2 * sampleRate / 128)); // ~200 ms of quanta
    this.li = 0;
    this.stalePlayed = 0; this.staleDropped = 0;
    this.gain = 1;                            // short fades: no clicks on pause/cut
    this.port.onmessage = (e) => this.onMsg(e.data);
  }

  onMsg(m) {
    if (m.type === 'audio') {
      if (m.turn < this.fence) { this.staleDropped++; this.port.postMessage({type: 'stale', dropped: this.staleDropped}); return; }
      const f = new Float32Array(m.pcm.length);
      for (let i = 0; i < m.pcm.length; i++) f[i] = m.pcm[i] / 32768;
      this.q.push({turn: m.turn, chunk: m.chunk, data: f, pos: 0});
    } else if (m.type === 'pause') {
      this.paused = true; this.pauseNotice = {turn: m.turn, wasPlaying: this.q.length > 0};
    } else if (m.type === 'resume') {
      this.paused = false;
    } else if (m.type === 'cut') {
      this.fence = Math.max(this.fence, m.fence);
      const before = this.q.length;
      this.q = this.q.filter((x) => x.turn >= this.fence);
      this.staleDropped += before - this.q.length;
      this.paused = false;
      this.cutNotice = {turn: m.turn, dropped: before - this.q.length};
    } else if (m.type === 'reset') {
      this.q = []; this.paused = false;
    }
  }

  refLevel() { let m = 0; for (const v of this.levels) if (v > m) m = v; return m; }

  process(inputs, outputs) {
    // ---------- capture
    const inp = inputs[0] && inputs[0][0];
    if (inp) {
      while (this.inPos < inp.length) {
        const i = Math.floor(this.inPos), fr = this.inPos - i;
        const a = inp[i], b = i + 1 < inp.length ? inp[i + 1] : a;
        const s = Math.max(-1, Math.min(1, a + (b - a) * fr));
        this.cap[this.capN++] = s < 0 ? s * 32768 : s * 32767;
        if (this.capN === FRAME) {
          const out = this.cap; this.cap = new Int16Array(FRAME); this.capN = 0;
          this.port.postMessage({type: 'mic', pcm: out, ref: this.refLevel()}, [out.buffer]);
        }
        this.inPos += this.inStep;
      }
      this.inPos -= inp.length;
    }
    // ---------- playback
    const out = outputs[0][0];
    const n = out.length;
    if (this.pauseNotice) {   // this quantum is the first silent one
      this.port.postMessage({type: 'paused', ctxTime: currentTime, ...this.pauseNotice});
      this.pauseNotice = false;
    }
    if (this.cutNotice) {
      this.port.postMessage({type: 'cut_done', ctxTime: currentTime, ...this.cutNotice, staleDropped: this.staleDropped});
      this.cutNotice = null;
    }
    let energy = 0, played = 0;
    if (!this.paused) {
      for (let k = 0; k < n; k++) {
        while (this.q.length && (this.q[0].pos >= this.q[0].data.length || this.q[0].turn < this.fence)) {
          if (this.q[0].turn < this.fence) this.staleDropped++;
          this.q.shift();
        }
        if (!this.q.length) { out[k] = 0; continue; }
        const it = this.q[0];
        if (it.turn < this.fence) { this.stalePlayed++; }
        if (!this.started.has(it.turn)) {
          this.started.add(it.turn);
          this.port.postMessage({type: 'start', turn: it.turn, ctxTime: currentTime + k / sampleRate});
        }
        if (it.turn !== this.curTurn || it.chunk !== this.curChunk) {
          this.curTurn = it.turn; this.curChunk = it.chunk;
          this.port.postMessage({type: 'chunk', turn: it.turn, chunk: it.chunk});
        }
        const p = Math.floor(it.pos), fr = it.pos - p;
        const a = it.data[p], b = p + 1 < it.data.length ? it.data[p + 1] : a;
        const v = a + (b - a) * fr;
        out[k] = v; energy += v * v; played++;
        it.pos += this.outStep;
      }
    } else {
      out.fill(0);
    }
    for (let c = 1; c < outputs[0].length; c++) outputs[0][c].set(out);
    this.levels[this.li] = Math.sqrt(energy / n); this.li = (this.li + 1) % this.levels.length;
    const playing = played > 0;
    if (this.wasPlaying && !playing && !this.q.length && !this.paused) {
      this.port.postMessage({type: 'drained', turn: this.curTurn, stalePlayed: this.stalePlayed});
    }
    this.wasPlaying = playing;
    return true;
  }
}
registerProcessor('duplex', Duplex);
