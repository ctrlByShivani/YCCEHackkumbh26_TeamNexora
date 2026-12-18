import { afterEach, describe, expect, it, vi } from 'vitest';
import { loadConfig } from '../config/env.js';
import { OllamaProvider } from '../providers/OllamaProvider.js';
import { ConversationService } from '../services/ConversationService.js';
import { QuotaManager } from '../services/QuotaManager.js';
import { KnowledgeRetrievalService } from '../tools/KnowledgeRetrieval.js';
import { TutorToolExecutor } from '../tools/toolExecutor.js';
import type { SessionSettings, TutorEvent } from '../providers/types.js';

const settings: SessionSettings = {
  language: 'en',
  level: 'school',
  subject: 'Physics',
  providerMode: 'ollama-only',
};

function createProvider() {
  const conversation = new ConversationService();
  const quota = new QuotaManager({
    geminiConfigured: false,
    groqConfigured: false,
    ollamaConfigured: true,
  });
  const provider = new OllamaProvider(
    loadConfig({ OLLAMA_BASE_URL: 'http://127.0.0.1:11434', OLLAMA_MODEL: 'lfm3:1.7b' }),
    conversation,
    quota,
    new TutorToolExecutor(new KnowledgeRetrievalService()),
    settings
  );
  const events: TutorEvent[] = [];
  provider.onEvent((event) => events.push(event));
  return { provider, conversation, quota, events };
}

function tagsResponse(models: Array<{ name: string }>): Response {
  return new Response(JSON.stringify({ models }), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

function chatResponse(lines: string[]): Response {
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      const encoder = new TextEncoder();
      for (const line of lines) controller.enqueue(encoder.encode(line));
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { 'Content-Type': 'application/x-ndjson' },
  });
}

function ollamaLine(content: string, done = false): string {
  return `${JSON.stringify({ message: { content }, done })}\n`;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('OllamaProvider', () => {
  it('connects and emits streamed tutor text, TTS chunks, and completion', async () => {
    const { provider, events } = createProvider();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).endsWith('/api/tags')) {
        return tagsResponse([{ name: 'lfm3:1.7b' }]);
      }
      return chatResponse([ollamaLine('The force '), ollamaLine('equals mass times acceleration.')]);
    });
    vi.stubGlobal('fetch', fetchMock);

    await provider.sendTextTurn('What is force?');

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe('http://127.0.0.1:11434/api/tags');
    const chatRequest = JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body)) as {
      model: string;
      stream: boolean;
    };
    expect(chatRequest).toMatchObject({ model: 'lfm3:1.7b', stream: true });

    const tutorEvents = events.filter((event) => event.type === 'transcript' && event.role === 'tutor');
    expect(tutorEvents.at(-1)).toMatchObject({
      text: 'The force equals mass times acceleration.',
      isFinal: true,
    });
    const streamedEvents = tutorEvents.filter(
      (event): event is Extract<TutorEvent, { type: 'transcript' }> => event.type === 'transcript' && !event.isFinal
    );
    expect(streamedEvents.map((event) => event.delta)).toEqual([
      'The force ',
      'equals mass times acceleration.',
    ]);

    const ttsEvents = events.filter(
      (event): event is Extract<TutorEvent, { type: 'tts_chunk' }> => event.type === 'tts_chunk'
    );
    expect(ttsEvents.length).toBeGreaterThan(0);
    const completed = events.at(-1);
    expect(completed).toMatchObject({ type: 'turn_complete', interrupted: false });
    if (tutorEvents.at(-1)?.type === 'transcript' && completed?.type === 'turn_complete') {
      expect(tutorEvents.at(-1)?.responseId).toMatch(/^ollama_/);
      expect(new Set([
        ...streamedEvents.map((event) => event.responseId),
        ...ttsEvents.map((event) => event.responseId),
        completed.responseId,
      ])).toEqual(new Set([tutorEvents.at(-1)?.responseId]));
      expect(new Set([
        ...streamedEvents.map((event) => event.generationId),
        ...ttsEvents.map((event) => event.generationId),
        completed.generationId,
      ])).toEqual(new Set([provider.getStatus().generationId]));
    }
  });

  it('sends the system prompt and prior committed conversation exactly once', async () => {
    const { provider, conversation } = createProvider();
    const requests: Array<{ messages: Array<{ role: string; content: string }> }> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/api/tags')) {
        return tagsResponse([{ name: 'lfm3:1.7b' }]);
      }
      requests.push(JSON.parse(String(init?.body)) as (typeof requests)[number]);
      return chatResponse([ollamaLine('First answer.')]);
    });
    vi.stubGlobal('fetch', fetchMock);

    await provider.sendTextTurn('First question');
    const firstResponse = conversation.getTurns().find((turn) => turn.role === 'student');
    expect(firstResponse).toBeDefined();
    conversation.recordTutorTurn({
      id: 'played-response',
      playedText: 'First answer.',
      wasInterrupted: false,
    });
    await provider.sendTextTurn('Follow-up question');

    const messages = requests[1]?.messages ?? [];
    expect(messages[0]).toMatchObject({ role: 'system' });
    expect(messages[0]?.content).toContain('No calculator or knowledge-retrieval tool is connected');
    expect(messages.filter((message) => message.content === 'First question')).toHaveLength(1);
    expect(messages.filter((message) => message.content === 'First answer.')).toHaveLength(1);
    expect(messages.filter((message) => message.content === 'Follow-up question')).toHaveLength(1);
    expect(conversation.getTurns().filter((turn) => turn.text === 'Follow-up question')).toHaveLength(1);
  });

  it('aborts an interrupted stream, suppresses stale chunks, and accepts a later turn', async () => {
    const { provider, events } = createProvider();
    let firstStreamController: ReadableStreamDefaultController<Uint8Array> | null = null;
    let firstSignal: AbortSignal | undefined;
    let chatCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/api/tags')) {
        return tagsResponse([{ name: 'lfm3:1.7b' }]);
      }
      chatCount += 1;
      if (chatCount > 1) return chatResponse([ollamaLine('Fresh response.')]);
      firstSignal = init?.signal ?? undefined;
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          firstStreamController = controller;
          controller.enqueue(new TextEncoder().encode(ollamaLine('Partial response.')));
        },
      });
      return new Response(stream, { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);

    const firstTurn = provider.sendTextTurn('First turn');
    await vi.waitFor(() =>
      expect(events.some((event) => event.type === 'transcript' && event.text === 'Partial response.')).toBe(true)
    );
    const interruptedId = provider.getStatus().activeResponseId;
    await provider.interrupt(interruptedId ?? '');
    expect(firstSignal?.aborted).toBe(true);

    const secondTurn = provider.sendTextTurn('Second turn');
    firstStreamController?.enqueue(new TextEncoder().encode(ollamaLine('Stale response.')));
    firstStreamController?.close();
    await Promise.all([firstTurn, secondTurn]);

    expect(events.some((event) => event.type === 'transcript' && event.text.includes('Stale response.'))).toBe(false);
    expect(events.some((event) => event.type === 'transcript' && event.text === 'Fresh response.')).toBe(true);
    expect(provider.getStatus().activeResponseId).toBeNull();
  });

  it('reports an unavailable Ollama server', async () => {
    const { provider, events } = createProvider();
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('unavailable', { status: 503 }))
    );

    await expect(provider.connect()).rejects.toThrow(/HTTP 503/);
    expect(provider.getStatus().state).toBe('error');
    expect(events.some((event) => event.type === 'provider_error')).toBe(true);
  });

  it('reports a model that is not installed', async () => {
    const { provider, events } = createProvider();
    vi.stubGlobal('fetch', vi.fn(async () => tagsResponse([{ name: 'other-model:latest' }])));

    await expect(provider.connect()).rejects.toThrow(/lfm3:1.7b.*not installed/i);
    expect(events.some((event) => event.type === 'provider_error')).toBe(true);
  });

  it('reports an empty model response instead of completing an empty turn', async () => {
    const { provider, events } = createProvider();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) =>
        String(input).endsWith('/api/tags')
          ? tagsResponse([{ name: 'lfm3:1.7b' }])
          : chatResponse([ollamaLine('', true)])
      )
    );

    await provider.sendTextTurn('Say something');

    expect(events.some((event) => event.type === 'provider_error' && event.provider === 'ollama')).toBe(true);
    expect(events.some((event) => event.type === 'turn_complete' && !event.interrupted)).toBe(false);
  });

  it('reports unsupported audio without attempting to buffer or transcribe it', () => {
    const { provider, events } = createProvider();

    provider.sendAudio(new ArrayBuffer(16));
    provider.sendAudio(new ArrayBuffer(16));
    provider.sendAudioStreamEnd();

    const audioErrors = events.filter(
      (event) => event.type === 'provider_error' && event.classified.message.includes('Audio input')
    );
    expect(audioErrors).toHaveLength(1);
  });

  it('keeps histories and requests isolated across provider instances', async () => {
    const first = createProvider();
    const second = createProvider();
    const postedMessages: Array<Array<{ content: string }>> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/api/tags')) {
        return tagsResponse([{ name: 'lfm3:1.7b' }]);
      }
      const body = JSON.parse(String(init?.body)) as { messages: Array<{ content: string }> };
      postedMessages.push(body.messages);
      return chatResponse([ollamaLine('Separate response.')]);
    });
    vi.stubGlobal('fetch', fetchMock);

    await Promise.all([
      first.provider.sendTextTurn('Question for session one'),
      second.provider.sendTextTurn('Question for session two'),
    ]);

    expect(postedMessages).toHaveLength(2);
    expect(postedMessages.find((messages) => messages.some((message) => message.content === 'Question for session one')))
      .toBeDefined();
    expect(postedMessages.find((messages) => messages.some((message) => message.content === 'Question for session two')))
      .toBeDefined();
    expect(first.conversation.getTurns().some((turn) => turn.text === 'Question for session two')).toBe(false);
    expect(second.conversation.getTurns().some((turn) => turn.text === 'Question for session one')).toBe(false);
  });
});
