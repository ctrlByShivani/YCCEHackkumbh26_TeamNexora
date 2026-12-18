import { KokoroTTS, env as kokoroEnv } from 'kokoro-js';

const workerScope = self as unknown as {
  postMessage: (message: unknown, transfer?: Transferable[]) => void;
  onmessage: ((event: MessageEvent) => void) | null;
};

let ttsInstance: KokoroTTS | null = null;
let loadPromise: Promise<KokoroTTS> | null = null;
let activeGeneration = 0;

async function ensureKokoro(): Promise<KokoroTTS> {
  if (ttsInstance) return ttsInstance;
  if (loadPromise) return loadPromise;

  kokoroEnv.wasmPaths = '/kokoro-ort/';
  workerScope.postMessage({ type: 'status', status: 'loading', message: 'Loading Kokoro 82M ONNX (q8 WASM)...' });

  loadPromise = KokoroTTS.from_pretrained('onnx-community/Kokoro-82M-v1.0-ONNX', {
    dtype: 'q8',
    device: 'wasm',
    progress_callback: (info: { status?: string; progress?: number; file?: string }) => {
      if (info.status === 'progress' && typeof info.progress === 'number') {
        workerScope.postMessage({
          type: 'progress',
          progress: Math.round(info.progress),
          file: info.file ?? '',
        });
      }
    },
  }).then((instance) => {
    ttsInstance = instance;
    workerScope.postMessage({ type: 'status', status: 'ready', message: 'Kokoro 82M ONNX ready' });
    return instance;
  }).catch((err) => {
    loadPromise = null;
    throw err;
  });

  return loadPromise;
}

workerScope.onmessage = async (event: MessageEvent) => {
  const msg = event.data;
  if (!msg || typeof msg !== 'object') return;

  if (msg.type === 'reset') {
    activeGeneration = 0;
    return;
  }

  if (msg.type === 'cancel') {
    activeGeneration = Math.max(activeGeneration + 1, Number(msg.generationId ?? activeGeneration + 1));
    return;
  }

  if (msg.type === 'preload') {
    try {
      await ensureKokoro();
    } catch (err) {
      workerScope.postMessage({
        type: 'status',
        status: 'error',
        message: err instanceof Error ? err.message : 'Failed to load Kokoro TTS',
      });
    }
    return;
  }

  if (msg.type === 'synthesize') {
    const jobGen = Number(msg.generationId ?? 0);
    if (jobGen < activeGeneration) return;

    try {
      const tts = await ensureKokoro();
      if (jobGen < activeGeneration) return;

      const rawAudio = await tts.generate(String(msg.text ?? ''), {
        voice: msg.voice ?? 'af_heart',
        speed: typeof msg.speed === 'number' ? msg.speed : 1.0,
      });

      if (jobGen < activeGeneration) return;

      const samples = new Float32Array(rawAudio.audio);
      workerScope.postMessage(
        {
          type: 'audio',
          jobId: msg.jobId,
          responseId: msg.responseId,
          generationId: jobGen,
          sampleRate: rawAudio.sampling_rate || 24000,
          samples,
        },
        [samples.buffer]
      );
    } catch (err) {
      workerScope.postMessage({
        type: 'synth_error',
        jobId: msg.jobId,
        responseId: msg.responseId,
        generationId: jobGen,
        message: err instanceof Error ? err.message : 'Kokoro synthesis failed',
      });
    }
  }
};
