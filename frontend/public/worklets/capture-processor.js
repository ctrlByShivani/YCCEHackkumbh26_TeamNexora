/**
 * CaptureAndGateProcessor
 * Runs inside AudioWorkletGlobalScope for low-latency adaptive noise gating,
 * clipping prevention, and 16 kHz resampling into 512-sample (32 ms) Silero VAD frames.
 */
class CaptureAndGateProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetSampleRate = 16000;
    this.frameSize16k = 512; // 32ms @ 16kHz for Silero VAD v5
    this.noiseGateEnabled = true;
    this.strength = 'standard'; // 'off' | 'standard' | 'aggressive'
    this.muted = false;

    // Rolling noise floor & gate envelope
    this.noiseFloor = 0.005;
    this.gateOpen = false;
    this.gateGain = 1.0;
    this.holdFramesRemaining = 0;

    // Resampler state
    this.phase = 0;
    this.prevSample = 0;

    // Output 512-sample 16kHz accumulator
    this.outFrame = new Float32Array(this.frameSize16k);
    this.outIndex = 0;
    this.rawRmsAcc = 0;
    this.gatedRmsAcc = 0;
    this.blockCount = 0;

    this.port.onmessage = (event) => {
      const msg = event.data;
      if (!msg || typeof msg !== 'object') return;
      if (msg.type === 'config') {
        if (typeof msg.noiseGateEnabled === 'boolean') {
          this.noiseGateEnabled = msg.noiseGateEnabled;
        }
        if (typeof msg.strength === 'string') {
          this.strength = msg.strength;
        }
        if (typeof msg.muted === 'boolean') {
          this.muted = msg.muted;
        }
      }
    };
  }

  getThresholds() {
    if (!this.noiseGateEnabled || this.strength === 'off') {
      return { enabled: false, openMult: 1, closeMult: 1, minFloor: 0 };
    }
    if (this.strength === 'aggressive') {
      return { enabled: true, openMult: 2.8, closeMult: 1.85, minFloor: 0.0045 };
    }
    return { enabled: true, openMult: 2.1, closeMult: 1.45, minFloor: 0.0022 };
  }

  softClip(x) {
    if (x > 0.96 || x < -0.96) {
      return Math.tanh(x);
    }
    return x;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input || input.length === 0) {
      return true;
    }

    if (this.muted) {
      this.outIndex = 0;
      this.gateOpen = false;
      this.gateGain = 0;
      return true;
    }

    // 1. Compute block RMS energy
    let sumSq = 0;
    for (let i = 0; i < input.length; i++) {
      const s = input[i];
      sumSq += s * s;
    }
    const blockRms = Math.sqrt(sumSq / input.length);

    // 2. Rolling noise floor estimation (adapts down quickly, up slowly only on quiet blocks)
    if (blockRms < this.noiseFloor) {
      this.noiseFloor = this.noiseFloor * 0.92 + blockRms * 0.08;
    } else if (blockRms < this.noiseFloor * 2.1 && !this.gateOpen) {
      this.noiseFloor = this.noiseFloor * 0.992 + blockRms * 0.008;
    }
    this.noiseFloor = Math.max(0.0008, Math.min(0.06, this.noiseFloor));

    // 3. Adaptive noise gate with hysteresis & holdover
    const cfg = this.getThresholds();
    let targetGain = 1.0;

    if (cfg.enabled) {
      const openThresh = this.noiseFloor * cfg.openMult + cfg.minFloor;
      const closeThresh = this.noiseFloor * cfg.closeMult + cfg.minFloor * 0.65;

      if (this.gateOpen) {
        if (blockRms >= closeThresh) {
          this.holdFramesRemaining = 45; // ~120ms holdover at 128 samples / 48kHz
        } else if (this.holdFramesRemaining > 0) {
          this.holdFramesRemaining -= 1;
        } else {
          this.gateOpen = false;
        }
      } else if (blockRms >= openThresh) {
        this.gateOpen = true;
        this.holdFramesRemaining = 45;
      }

      // Keep pre-roll & VAD speech waveform intact (Silero VAD gates upstream transmission)
      // while reporting gateOpen + gentle 0.55x reduction on closed background frames
      targetGain = this.gateOpen ? 1.0 : 0.55;
    } else {
      this.gateOpen = true;
      targetGain = 1.0;
    }

    // Attack/release smoothing per block (~4ms attack, ~45ms release)
    const coeff = targetGain > this.gateGain ? 0.55 : 0.12;
    this.gateGain += (targetGain - this.gateGain) * coeff;

    let gatedSq = 0;
    const ratio = sampleRate / this.targetSampleRate;

    // 4. Apply gain, soft clipping, and anti-aliased resampling to 16 kHz
    if (Math.abs(ratio - 3) < 0.001) {
      // Exact 48 kHz -> 16 kHz 3-tap boxcar anti-alias decimation
      let i = Math.floor(this.phase);
      while (i + 2 < input.length) {
        const s0 = this.softClip(input[i] * this.gateGain);
        const s1 = this.softClip(input[i + 1] * this.gateGain);
        const s2 = this.softClip(input[i + 2] * this.gateGain);
        const avg = (s0 + s1 + s2) / 3;
        gatedSq += avg * avg;

        this.outFrame[this.outIndex++] = avg;
        if (this.outIndex >= this.frameSize16k) {
          this.flushFrame(blockRms, Math.sqrt(gatedSq / Math.max(1, this.outIndex)));
          gatedSq = 0;
        }
        i += 3;
      }
      this.phase = i + 3 - input.length;
      if (this.phase >= 3) this.phase -= 3;
    } else {
      // General fractional linear resampler (e.g. 44.1 kHz -> 16 kHz)
      while (this.phase < input.length) {
        const idx0 = Math.floor(this.phase);
        const frac = this.phase - idx0;
        const s0 = idx0 < 0 ? this.prevSample : input[idx0];
        const s1 = idx0 + 1 < input.length ? input[idx0 + 1] : input[input.length - 1];
        const interp = this.softClip((s0 + (s1 - s0) * frac) * this.gateGain);
        gatedSq += interp * interp;

        this.outFrame[this.outIndex++] = interp;
        if (this.outIndex >= this.frameSize16k) {
          this.flushFrame(blockRms, Math.sqrt(gatedSq / Math.max(1, this.outIndex)));
          gatedSq = 0;
        }
        this.phase += ratio;
      }
      this.phase -= input.length;
      this.prevSample = input[input.length - 1];
    }

    this.rawRmsAcc += blockRms;
    this.gatedRmsAcc += blockRms * this.gateGain;
    this.blockCount += 1;

    return true;
  }

  flushFrame(fallbackRawRms, fallbackGatedRms) {
    const completed = this.outFrame;
    this.outFrame = new Float32Array(this.frameSize16k);
    this.outIndex = 0;

    const count = Math.max(1, this.blockCount);
    const rawRms = this.blockCount > 0 ? this.rawRmsAcc / count : fallbackRawRms;
    const gatedRms = this.blockCount > 0 ? this.gatedRmsAcc / count : fallbackGatedRms;
    this.rawRmsAcc = 0;
    this.gatedRmsAcc = 0;
    this.blockCount = 0;

    this.port.postMessage(
      {
        type: 'frame',
        frame: completed,
        rawRms,
        gatedRms,
        noiseFloor: this.noiseFloor,
        gateOpen: this.gateOpen,
      },
      [completed.buffer]
    );
  }
}

registerProcessor('capture-and-gate-processor', CaptureAndGateProcessor);
