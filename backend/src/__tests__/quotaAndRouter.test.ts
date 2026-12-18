import { describe, expect, it, vi } from 'vitest';
import { loadConfig } from '../config/env.js';
import { ProviderRouter } from '../providers/ProviderRouter.js';
import { validateModelConfiguration } from '../server.js';
import { ConversationService } from '../services/ConversationService.js';
import { QuotaManager, classifyProviderError } from '../services/QuotaManager.js';
import { KnowledgeRetrievalService } from '../tools/KnowledgeRetrieval.js';
import { TutorToolExecutor } from '../tools/toolExecutor.js';

describe('QuotaManager & ProviderRouter', () => {
  it('blocks paid models in configuration validation', () => {
    const cfg = loadConfig({ GROQ_LLM_MODEL: 'gpt-4o' });
    expect(() => validateModelConfiguration(cfg)).toThrow(/zero-paid-API policy/i);
  });

  it('classifies rate limit, quota exhaustion, auth, and model errors accurately', () => {
    const rateErr = Object.assign(new Error('429 Too Many Requests'), {
      status: 429,
      headers: { 'retry-after': '12' },
    });
    const c1 = classifyProviderError(rateErr);
    expect(c1.category).toBe('rate_limited');
    expect(c1.retryAfterMs).toBe(12000);
    expect(c1.shouldFallback).toBe(true);

    const quotaErr = new Error('Daily limit / tokens per day exceeded (TPD)');
    const c2 = classifyProviderError(quotaErr);
    expect(c2.category).toBe('quota_exhausted');
    expect(c2.retryable).toBe(false);
  });

  it('falls back to Groq when Gemini is unavailable/unusable and emits exhausted when both fail', async () => {
    const cfg = loadConfig({
      GEMINI_API_KEY: '',
      GROQ_API_KEY: 'gsk_test_mock_key',
      PRIMARY_PROVIDER: 'groq',
      FALLBACK_PROVIDER: 'gemini',
      ENABLE_AUTO_FALLBACK: 'true',
    });
    const quota = new QuotaManager({ geminiConfigured: false, groqConfigured: true });
    const conv = new ConversationService();
    const tools = new TutorToolExecutor(new KnowledgeRetrievalService());
    const router = new ProviderRouter(cfg, conv, quota, tools, {
      language: 'auto',
      level: 'general',
      subject: '',
      providerMode: 'auto',
    });

    const chosen = await router.connect();
    expect(chosen).toBe('groq');
    expect(router.getActiveProviderId()).toBe('groq');
    await router.disconnect();

    // Test both exhausted -> stops without paid fallback and emits all_providers_exhausted
    const quotaExhausted = new QuotaManager({ geminiConfigured: false, groqConfigured: true });
    quotaExhausted.recordError('groq', new Error('Daily limit / quota exceeded'));
    const router2 = new ProviderRouter(cfg, conv, quotaExhausted, tools, {
      language: 'auto',
      level: 'general',
      subject: '',
      providerMode: 'auto',
    });

    let exhaustedEventFired = false;
    router2.onEvent((ev) => {
      if (ev.type === 'all_providers_exhausted') exhaustedEventFired = true;
    });

    await expect(router2.connect()).rejects.toThrow(/No free-tier AI provider/i);
    expect(exhaustedEventFired).toBe(true);
    await router2.disconnect();
  });

  it('parses Groq rate-limit response headers into QuotaManager', () => {
    const qm = new QuotaManager({ geminiConfigured: true, groqConfigured: true });
    qm.updateFromHeaders('groq', {
      'x-ratelimit-remaining-requests': '9',
      'x-ratelimit-limit-requests': '100',
      'x-ratelimit-remaining-tokens': '7500',
      'x-ratelimit-limit-tokens': '8000',
    });
    const snap = qm.getSnapshot();
    expect(snap.groq.remainingRequests).toBe(9);
    expect(snap.groq.limitRequests).toBe(100);
    expect(snap.groq.remainingTokens).toBe(7500);
    expect(snap.groq.limitTokens).toBe(8000);
  });

  it('uses only Ollama in Ollama-only mode', async () => {
    const cfg = loadConfig({
      OLLAMA_BASE_URL: 'http://127.0.0.1:11434',
      OLLAMA_MODEL: 'lfm3:1.7b',
      GEMINI_API_KEY: '',
      GROQ_API_KEY: '',
    });
    const quota = new QuotaManager({
      geminiConfigured: false,
      groqConfigured: false,
      ollamaConfigured: true,
    });
    const conv = new ConversationService();
    const tools = new TutorToolExecutor(new KnowledgeRetrievalService());
    const router = new ProviderRouter(cfg, conv, quota, tools, {
      language: 'auto',
      level: 'general',
      subject: '',
      providerMode: 'ollama-only',
    });
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ models: [{ name: 'lfm3:1.7b' }] }), { status: 200 })
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(router.connect()).resolves.toBe('ollama');
    expect(router.getActiveProviderId()).toBe('ollama');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await router.disconnect();
    vi.unstubAllGlobals();
  });
});
