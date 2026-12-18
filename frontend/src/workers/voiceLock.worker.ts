import * as ort from 'onnxruntime-web/wasm';

const MODEL_URL =
  'https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512/resolve/main/voxceleb_ECAPA512.onnx';
const CACHE_NAME = 'tutor-ai-voice-lock-v1';

let session: ort.InferenceSession | null = null;
let loadPromise: Promise<ort.InferenceSession> | null = null;

// Precomputed FFT & Mel filterbank tables for 16 kHz, 512-pt FFT, 80 Mel bins
const SAMPLE_RATE = 16000;
const FRAME_LEN = 400; // 25ms
const FRAME_HOP = 160; // 10ms
const FFT_SIZE = 512;
const NUM_BINS = FFT_SIZE / 2 + 1;
const NUM_MEL = 80;

const poveyWindow = new Float32Array(FRAME_LEN);
for (let i = 0; i < FRAME_LEN; i++) {
  const hann = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (FRAME_LEN - 1));
  poveyWindow[i] = Math.pow(hann, 0.85);
}

function hzToMel(hz: number): number {
  return 1127 * Math.log(1 + hz / 700);
}

function melToHz(mel: number): number {
  return 700 * (Math.exp(mel / 1127) - 1);
}

const melFilterbank: Float32Array[] = (() => {
  const lowMel = hzToMel(20);
  const highMel = hzToMel(7600);
  const melPoints = new Float32Array(NUM_MEL + 2);
  for (let i = 0; i < NUM_MEL + 2; i++) {
    melPoints[i] = lowMel + ((highMel - lowMel) * i) / (NUM_MEL + 1);
  }
  const bins = Array.from(melPoints, (m) =>
    Math.floor(((FFT_SIZE + 1) * melToHz(m)) / SAMPLE_RATE)
  );
  const bank: Float32Array[] = [];
  for (let m = 1; m <= NUM_MEL; m++) {
    const filter = new Float32Array(NUM_BINS);
    const left = bins[m - 1];
    const center = bins[m];
    const right = bins[m + 1];
    for (let k = left; k < center; k++) {
      if (k >= 0 && k < NUM_BINS && center > left) {
        filter[k] = (k - left) / (center - left);
      }
    }
    for (let k = center; k <= right; k++) {
      if (k >= 0 && k < NUM_BINS && right > center) {
        filter[k] = (right - k) / (right - center);
      }
    }
    bank.push(filter);
  }
  return bank;
})();

function fftRealMagnitudeSq(frame: Float32Array, outPower: Float32Array): void {
  const n = FFT_SIZE;
  const re = new Float32Array(n);
  const im = new Float32Array(n);
  re.set(frame);

  // Bit-reversal permutation
  let j = 0;
  for (let i = 0; i < n; i++) {
    if (i < j) {
      const tr = re[i];
      re[i] = re[j];
      re[j] = tr;
    }
    let m = n >> 1;
    while (m >= 1 && j >= m) {
      j -= m;
      m >>= 1;
    }
    j += m;
  }

  // Iterative Cooley-Tukey FFT
  for (let size = 2; size <= n; size <<= 1) {
    const half = size >> 1;
    const step = (-2 * Math.PI) / size;
    for (let i = 0; i < n; i += size) {
      for (let k = 0; k < half; k++) {
        const angle = k * step;
        const wr = Math.cos(angle);
        const wi = Math.sin(angle);
        const idx1 = i + k;
        const idx2 = idx1 + half;
        const tr = wr * re[idx2] - wi * im[idx2];
        const ti = wr * im[idx2] + wi * re[idx2];
        re[idx2] = re[idx1] - tr;
        im[idx2] = im[idx1] - ti;
        re[idx1] += tr;
        im[idx1] += ti;
      }
    }
  }

  for (let k = 0; k < NUM_BINS; k++) {
    outPower[k] = re[k] * re[k] + im[k] * im[k];
  }
}

export function extractLogFbank80(samples16k: Float32Array): {
  feats: Float32Array;
  numFrames: number;
} {
  if (samples16k.length < FRAME_LEN) {
    return { feats: new Float32Array(0), numFrames: 0 };
  }

  const numFrames = Math.floor((samples16k.length - FRAME_LEN) / FRAME_HOP) + 1;
  const feats = new Float32Array(numFrames * NUM_MEL);
  const windowed = new Float32Array(FFT_SIZE);
  const power = new Float32Array(NUM_BINS);
  const means = new Float64Array(NUM_MEL);

  for (let t = 0; t < numFrames; t++) {
    const offset = t * FRAME_HOP;
    windowed.fill(0);

    // DC offset removal + pre-emphasis (0.97) + Povey window
    let mean = 0;
    for (let i = 0; i < FRAME_LEN; i++) mean += samples16k[offset + i];
    mean /= FRAME_LEN;

    let prev = samples16k[offset] - mean;
    windowed[0] = prev * poveyWindow[0];
    for (let i = 1; i < FRAME_LEN; i++) {
      const cur = samples16k[offset + i] - mean;
      windowed[i] = (cur - 0.97 * prev) * poveyWindow[i];
      prev = cur;
    }

    fftRealMagnitudeSq(windowed, power);

    const rowBase = t * NUM_MEL;
    for (let m = 0; m < NUM_MEL; m++) {
      const filt = melFilterbank[m];
      let energy = 0;
      for (let k = 0; k < NUM_BINS; k++) {
        energy += power[k] * filt[k];
      }
      const logE = Math.log(Math.max(energy, 1e-10));
      feats[rowBase + m] = logE;
      means[m] += logE;
    }
  }

  // Per-utterance Cepstral Mean Normalization (CMVN) expected by Wespeaker ECAPA-TDNN
  for (let m = 0; m < NUM_MEL; m++) {
    const mMean = means[m] / numFrames;
    for (let t = 0; t < numFrames; t++) {
      feats[t * NUM_MEL + m] -= mMean;
    }
  }

  return { feats, numFrames };
}

function l2Normalize(vec: Float32Array): Float32Array {
  let norm = 0;
  for (let i = 0; i < vec.length; i++) norm += vec[i] * vec[i];
  const inv = norm > 0 ? 1 / Math.sqrt(norm) : 1;
  const out = new Float32Array(vec.length);
  for (let i = 0; i < vec.length; i++) out[i] = vec[i] * inv;
  return out;
}

async function ensureModel(): Promise<ort.InferenceSession> {
  if (session) return session;
  if (loadPromise) return loadPromise;

  ort.env.wasm.wasmPaths = '/vad/';
  ort.env.wasm.numThreads = 1;
  ort.env.logLevel = 'error';

  self.postMessage({ type: 'status', status: 'loading' });

  loadPromise = (async () => {
    let modelBytes: ArrayBuffer | null = null;
    try {
      const cache = await caches.open(CACHE_NAME);
      const cached = await cache.match(MODEL_URL);
      if (cached) {
        modelBytes = await cached.arrayBuffer();
      } else {
        const res = await fetch(MODEL_URL);
        if (!res.ok) {
          throw new Error(`HTTP ${res.status} fetching ECAPA-TDNN ONNX model`);
        }
        modelBytes = await res.arrayBuffer();
        try {
          await cache.put(MODEL_URL, new Response(modelBytes, { headers: res.headers }));
        } catch {
          // Ignore CacheStorage quota error
        }
      }
    } catch (err) {
      loadPromise = null;
      throw err;
    }

    const created = await ort.InferenceSession.create(modelBytes, {
      executionProviders: ['wasm'],
    });
    session = created;
    self.postMessage({ type: 'status', status: 'ready' });
    return created;
  })();

  return loadPromise;
}

async function computeEmbedding(samples16k: Float32Array): Promise<Float32Array> {
  const s = await ensureModel();
  const { feats, numFrames } = extractLogFbank80(samples16k);
  if (numFrames < 25) {
    throw new Error('Speech segment too short for speaker embedding extraction');
  }

  const inputName = s.inputNames[0] ?? 'feats';
  const outputName = s.outputNames[0] ?? 'embs';
  const tensor = new ort.Tensor('float32', feats, [1, numFrames, NUM_MEL]);
  const results = await s.run({ [inputName]: tensor });
  tensor.dispose();

  const outTensor = results[outputName];
  if (!outTensor || !outTensor.data) {
    throw new Error('Speaker verification model produced empty embedding');
  }

  return l2Normalize(new Float32Array(outTensor.data as Float32Array));
}

self.onmessage = async (event: MessageEvent) => {
  const msg = event.data;
  if (!msg || typeof msg !== 'object') return;

  try {
    if (msg.type === 'preload') {
      await ensureModel();
      return;
    }

    if (msg.type === 'embed') {
      const audio = msg.audio as Float32Array;
      const embedding = await computeEmbedding(audio);
      self.postMessage(
        {
          type: 'embedding',
          requestId: msg.requestId,
          purpose: msg.purpose,
          embedding: Array.from(embedding),
        }
      );
      return;
    }

    if (msg.type === 'dispose') {
      await session?.release();
      session = null;
      loadPromise = null;
    }
  } catch (err) {
    self.postMessage({
      type: 'error',
      requestId: msg.requestId,
      message: err instanceof Error ? err.message : String(err),
    });
  }
};
