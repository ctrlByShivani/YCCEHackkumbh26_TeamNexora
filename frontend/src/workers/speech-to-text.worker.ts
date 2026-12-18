import { env, pipeline } from '@huggingface/transformers';
import type { LanguagePreference } from '../types/tutor';

const workerScope = self as unknown as {
  postMessage: (message: unknown) => void;
  onmessage: ((event: MessageEvent) => void) | null;
};

type SpeechRecognizer = (
  audio: Float32Array,
  options?: { language?: string; task?: 'transcribe' }
) => Promise<{ text?: string } | Array<{ text?: string }>>;

let recognizer: SpeechRecognizer | null = null;
let loading: Promise<SpeechRecognizer> | null = null;

const LANGUAGE_NAMES: Partial<Record<LanguagePreference, string>> = {
  en: 'english',
  hi: 'hindi',
  mr: 'marathi',
};

async function ensureRecognizer(): Promise<SpeechRecognizer> {
  if (recognizer) return recognizer;
  if (loading) return loading;

  env.backends.onnx.wasm!.wasmPaths = '/vad/';
  env.backends.onnx.wasm!.numThreads = 1;
  loading = pipeline('automatic-speech-recognition', 'onnx-community/whisper-tiny', {
    dtype: 'q8',
    device: 'wasm',
  }).then((instance) => {
    recognizer = instance as unknown as SpeechRecognizer;
    return recognizer;
  }).catch((error: unknown) => {
    loading = null;
    throw error;
  });
  return loading;
}

workerScope.onmessage = async (event: MessageEvent) => {
  const message = event.data;
  if (!message || typeof message !== 'object') return;

  if (message.type === 'preload') {
    try {
      await ensureRecognizer();
      workerScope.postMessage({ type: 'ready' });
    } catch (error) {
      workerScope.postMessage({
        type: 'error',
        message: error instanceof Error ? error.message : 'Could not load the local speech model.',
      });
    }
    return;
  }

  if (message.type === 'transcribe') {
    const id = Number(message.id);
    try {
      const model = await ensureRecognizer();
      const startedAt = performance.now();
      const result = await model(message.samples as Float32Array, {
        ...(LANGUAGE_NAMES[message.language as LanguagePreference]
          ? { language: LANGUAGE_NAMES[message.language as LanguagePreference] }
          : {}),
        task: 'transcribe',
      });
      const text = Array.isArray(result)
        ? result.map((part) => part.text ?? '').join(' ').trim()
        : result.text?.trim() ?? '';
      workerScope.postMessage({
        type: 'result',
        id,
        text,
        latencyMs: Math.round(performance.now() - startedAt),
      });
    } catch (error) {
      workerScope.postMessage({
        type: 'error',
        id,
        message: error instanceof Error ? error.message : 'Local transcription failed.',
      });
    }
  }
};
