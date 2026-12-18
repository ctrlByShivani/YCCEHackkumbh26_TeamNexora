import { afterEach, describe, expect, it } from 'vitest';
import WebSocket from 'ws';
import { loadConfig } from '../config/env.js';
import { createTutorAppServer, type AppServerHandle } from '../server.js';
import { BINARY_FRAME_CLIENT_AUDIO, encodeServerAudioFrame } from '../websocket/protocol.js';

describe('HTTP & WebSocket Server Integration', () => {
  let handle: AppServerHandle | null = null;

  afterEach(async () => {
    if (handle) {
      await handle.close();
      handle = null;
    }
  });

  it('serves /health, calculator, and knowledge retrieval endpoints', async () => {
    const cfg = loadConfig({
      PORT: '8000',
      ALLOWED_ORIGIN: 'http://localhost:5173',
      MAX_CONCURRENT_SESSIONS: '2',
    });
    handle = createTutorAppServer(cfg);
    await new Promise<void>((resolve) => handle!.server.listen(0, resolve));
    const addr = handle.server.address();
    const port = typeof addr === 'object' && addr ? addr.port : 0;

    const healthRes = await fetch(`http://127.0.0.1:${port}/health`);
    expect(healthRes.status).toBe(200);
    const health = (await healthRes.json()) as {
      status: string;
      models: { geminiLive: string; groqLlm: string; groqStt: string; ollama: string };
      knowledgeBaseDocuments: number;
    };
    expect(health.status).toBe('ok');
    expect(health.models.geminiLive).toBe('gemini-live-1');
    expect(health.models.groqLlm).toBe('openai/gpt-oss-120b');
    expect(health.models.groqStt).toBe('whisper-large-v3-turbo');
    expect(health.models.ollama).toBe('lfm3:1.7b');
    expect(health.knowledgeBaseDocuments).toBeGreaterThan(0);

    const calcRes = await fetch(`http://127.0.0.1:${port}/api/tools/calculate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ expression: '2^10' }),
    });
    const calc = (await calcRes.json()) as { ok: boolean; numericValue: number };
    expect(calc.ok).toBe(true);
    expect(calc.numericValue).toBe(1024);

    const retRes = await fetch(`http://127.0.0.1:${port}/api/tools/retrieve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: 'binary search time complexity' }),
    });
    const ret = (await retRes.json()) as { grounded: boolean };
    expect(ret.grounded).toBe(true);
  });

  it('enforces WebSocket origin checks, session limits, ping/pong, and binary audio framing', async () => {
    const cfg = loadConfig({
      PORT: '8000',
      ALLOWED_ORIGIN: 'http://localhost:5173',
      MAX_CONCURRENT_SESSIONS: '1',
    });
    handle = createTutorAppServer(cfg);
    await new Promise<void>((resolve) => handle!.server.listen(0, resolve));
    const addr = handle.server.address();
    const port = typeof addr === 'object' && addr ? addr.port : 0;

    // 1. Reject disallowed origin
    await expect(
      new Promise<void>((resolve, reject) => {
        const badWs = new WebSocket(`ws://127.0.0.1:${port}/ws/tutor`, {
          headers: { origin: 'https://evil.example.com' },
        });
        badWs.on('open', () => reject(new Error('Should have rejected disallowed origin')));
        badWs.on('error', () => resolve());
      })
    ).resolves.toBeUndefined();

    // 2. Connect allowed origin
    const ws1 = new WebSocket(`ws://127.0.0.1:${port}/ws/tutor`, {
      headers: { origin: 'http://localhost:5173' },
    });

    const firstMsg = await new Promise<Record<string, unknown>>((resolve, reject) => {
      ws1.on('message', (data) => resolve(JSON.parse(data.toString()) as Record<string, unknown>));
      ws1.on('error', reject);
    });
    expect(firstMsg.type).toBe('session_created');

    // 3. Enforce MAX_CONCURRENT_SESSIONS = 1
    await expect(
      new Promise<void>((resolve, reject) => {
        const ws2 = new WebSocket(`ws://127.0.0.1:${port}/ws/tutor`, {
          headers: { origin: 'http://localhost:5173' },
        });
        ws2.on('open', () => reject(new Error('Should have rejected 2nd concurrent session')));
        ws2.on('error', () => resolve());
      })
    ).resolves.toBeUndefined();

    // 4. Verify ping/pong RTT echo & interrupt_ack & binary frame validation
    ws1.send(JSON.stringify({ type: 'ping', clientTs: 1234.5 }));
    const pongMsg = await new Promise<Record<string, unknown>>((resolve) => {
      ws1.once('message', (data) => resolve(JSON.parse(data.toString()) as Record<string, unknown>));
    });
    expect(pongMsg.type).toBe('pong');
    expect(pongMsg.clientTs).toBe(1234.5);

    // Send valid binary client audio frame
    const clientFrame = Buffer.alloc(5 + 1024);
    clientFrame.writeUInt8(BINARY_FRAME_CLIENT_AUDIO, 0);
    clientFrame.writeUInt32LE(0, 1);
    ws1.send(clientFrame);

    ws1.send(
      JSON.stringify({
        type: 'interrupt',
        responseId: 'resp_1',
        reason: 'vad_barge_in',
        playedText: 'partial',
      })
    );
    const ackMsg = await new Promise<Record<string, unknown>>((resolve) => {
      ws1.once('message', (data) => resolve(JSON.parse(data.toString()) as Record<string, unknown>));
    });
    expect(ackMsg.type).toBe('interrupt_ack');
    expect(ackMsg.generationId).toBe(1);

    // Server audio binary codec check
    const encodedServer = encodeServerAudioFrame({
      generationId: 2,
      sampleRate: 24000,
      responseId: 'gem_1',
      pcm: Buffer.from([1, 2, 3, 4]),
    });
    expect(encodedServer.readUInt32LE(5)).toBe(24000);

    ws1.close();
  });
});
