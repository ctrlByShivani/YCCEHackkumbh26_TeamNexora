import * as ort from 'onnxruntime-web/wasm';

const CONTEXT_SAMPLES = 64;
const EXPECTED_FRAME_SAMPLES = 512;

const workerScope = self as unknown as {
  postMessage: (message: unknown, transfer?: Transferable[]) => void;
  onmessage: ((event: MessageEvent) => void) | null;
};

let session: ort.InferenceSession | null = null;
let stateTensor: ort.Tensor | null = null;
let srTensor: ort.Tensor | null = null;
let contextBuffer = new Float32Array(CONTEXT_SAMPLES);

function createZeroState(): ort.Tensor {
  return new ort.Tensor('float32', new Float32Array(2 * 128), [2, 1, 128]);
}

async function initVad(modelUrl: string, wasmBasePath: string): Promise<void> {
  ort.env.wasm.wasmPaths = wasmBasePath;
  ort.env.wasm.numThreads = 1;
  ort.env.logLevel = 'error';

  const res = await fetch(modelUrl);
  if (!res.ok) {
    throw new Error(`Failed to fetch Silero VAD model (${res.status} ${res.statusText})`);
  }
  const modelBuffer = await res.arrayBuffer();
  session = await ort.InferenceSession.create(modelBuffer, {
    executionProviders: ['wasm'],
  });
  stateTensor = createZeroState();
  srTensor = new ort.Tensor('int64', BigInt64Array.from([16000n]), [1]);
  contextBuffer = new Float32Array(CONTEXT_SAMPLES);
}

async function processFrame(frame: Float32Array): Promise<{ speechProbability: number; inferenceMs: number }> {
  if (!session || !stateTensor || !srTensor) {
    throw new Error('VAD worker not initialized');
  }

  const t0 = performance.now();
  const inputLen = frame.length === EXPECTED_FRAME_SAMPLES ? EXPECTED_FRAME_SAMPLES : frame.length;
  const withContext = new Float32Array(CONTEXT_SAMPLES + inputLen);
  withContext.set(contextBuffer, 0);
  withContext.set(frame, CONTEXT_SAMPLES);
  contextBuffer = frame.slice(-CONTEXT_SAMPLES);

  const inputTensor = new ort.Tensor('float32', withContext, [1, withContext.length]);
  const outputs = await session.run({
    input: inputTensor,
    state: stateTensor,
    sr: srTensor,
  });

  stateTensor = outputs.stateN;
  const probRaw = outputs.output?.data?.[0];
  const speechProbability = typeof probRaw === 'number' ? probRaw : Number(probRaw ?? 0);

  inputTensor.dispose();
  return {
    speechProbability,
    inferenceMs: performance.now() - t0,
  };
}

workerScope.onmessage = async (event: MessageEvent) => {
  const msg = event.data;
  if (!msg || typeof msg !== 'object') return;

  try {
    if (msg.type === 'init') {
      await initVad(msg.modelUrl ?? '/vad/silero_vad_v5.onnx', msg.wasmBasePath ?? '/vad/');
      workerScope.postMessage({ type: 'ready' });
      return;
    }

    if (msg.type === 'reset') {
      if (stateTensor) stateTensor.dispose();
      stateTensor = createZeroState();
      contextBuffer = new Float32Array(CONTEXT_SAMPLES);
      return;
    }

    if (msg.type === 'frame') {
      const frame = msg.frame as Float32Array;
      const { speechProbability, inferenceMs } = await processFrame(frame);
      workerScope.postMessage(
        {
          type: 'vad_result',
          seq: msg.seq,
          capturedAtMs: msg.capturedAtMs,
          rawRms: msg.rawRms,
          gatedRms: msg.gatedRms,
          noiseFloor: msg.noiseFloor,
          gateOpen: msg.gateOpen,
          speechProbability,
          inferenceMs,
          frame,
        },
        [frame.buffer]
      );
      return;
    }

    if (msg.type === 'dispose') {
      await session?.release();
      session = null;
      stateTensor?.dispose();
      stateTensor = null;
      srTensor?.dispose();
      srTensor = null;
    }
  } catch (err) {
    workerScope.postMessage({
      type: 'error',
      message: err instanceof Error ? err.message : String(err),
    });
  }
};
