export type ProviderId = 'gemini' | 'groq' | 'ollama';

export interface ProviderQuotaInfo {
  provider: ProviderId;
  available: boolean;
  exhausted: boolean;
  cooldownUntilMs: number | null;
  consecutiveErrors: number;
  lastError: string | null;
  lastErrorCategory: ErrorCategory | null;
  remainingRequests: number | null;
  limitRequests: number | null;
  remainingTokens: number | null;
  limitTokens: number | null;
  resetRequests: string | null;
  resetTokens: string | null;
  sessionTokensUsed: number;
}

export type ErrorCategory =
  | 'quota_exhausted'
  | 'rate_limited'
  | 'auth_error'
  | 'model_unavailable'
  | 'transient_network'
  | 'timeout'
  | 'unknown';

export interface ClassifiedError {
  category: ErrorCategory;
  retryable: boolean;
  shouldFallback: boolean;
  retryAfterMs: number | null;
  message: string;
}

export function classifyProviderError(err: unknown): ClassifiedError {
  const rawMessage = err instanceof Error ? err.message : String(err ?? 'Unknown provider error');
  const lower = rawMessage.toLowerCase();

  const status =
    typeof err === 'object' && err !== null && 'status' in err
      ? Number((err as { status?: unknown }).status)
      : undefined;

  // Inspect explicit retry-after header if Groq/SDK exposed headers
  let retryAfterMs: number | null = null;
  if (typeof err === 'object' && err !== null && 'headers' in err) {
    const hdrs = (err as { headers?: Record<string, string> | Headers }).headers;
    const ra =
      hdrs instanceof Headers
        ? hdrs.get('retry-after')
        : typeof hdrs === 'object' && hdrs !== null
          ? hdrs['retry-after']
          : null;
    if (ra) {
      const sec = Number(ra);
      if (Number.isFinite(sec) && sec >= 0) {
        retryAfterMs = Math.ceil(sec * 1000);
      }
    }
  }

  if (
    status === 401 ||
    status === 403 ||
    lower.includes('api key not valid') ||
    lower.includes('invalid api key') ||
    lower.includes('unauthorized') ||
    lower.includes('permission_denied')
  ) {
    return {
      category: 'auth_error',
      retryable: false,
      shouldFallback: true,
      retryAfterMs: null,
      message: rawMessage,
    };
  }

  if (
    status === 404 ||
    lower.includes('model not found') ||
    lower.includes('not_found') ||
    lower.includes('unsupported model') ||
    lower.includes('is not supported for bidigeneratecontent') ||
    lower.includes('decommissioned')
  ) {
    return {
      category: 'model_unavailable',
      retryable: false,
      shouldFallback: true,
      retryAfterMs: null,
      message: rawMessage,
    };
  }

  if (
    lower.includes('daily limit') ||
    lower.includes('quota exceeded') ||
    lower.includes('exceeded your current quota') ||
    lower.includes('insufficient_quota') ||
    lower.includes('tokens per day') ||
    lower.includes('requests per day') ||
    lower.includes('rpd') ||
    lower.includes('tpd')
  ) {
    return {
      category: 'quota_exhausted',
      retryable: false,
      shouldFallback: true,
      retryAfterMs: retryAfterMs ?? 10 * 60_000,
      message: rawMessage,
    };
  }

  if (
    status === 429 ||
    lower.includes('resource_exhausted') ||
    lower.includes('rate limit') ||
    lower.includes('too many requests')
  ) {
    return {
      category: 'rate_limited',
      retryable: true,
      shouldFallback: true,
      retryAfterMs: retryAfterMs ?? 30_000,
      message: rawMessage,
    };
  }

  if (lower.includes('timeout') || lower.includes('timed out') || lower.includes('aborted')) {
    return {
      category: 'timeout',
      retryable: true,
      shouldFallback: true,
      retryAfterMs: null,
      message: rawMessage,
    };
  }

  if (
    status === 500 ||
    status === 502 ||
    status === 503 ||
    status === 504 ||
    lower.includes('econnreset') ||
    lower.includes('econnrefused') ||
    lower.includes('enotfound') ||
    lower.includes('unavailable') ||
    lower.includes('1011')
  ) {
    return {
      category: 'transient_network',
      retryable: true,
      shouldFallback: true,
      retryAfterMs: null,
      message: rawMessage,
    };
  }

  return {
    category: 'unknown',
    retryable: false,
    shouldFallback: true,
    retryAfterMs: null,
    message: rawMessage,
  };
}

export class QuotaManager {
  private state: Record<ProviderId, ProviderQuotaInfo>;

  constructor(configured: {
    geminiConfigured: boolean;
    groqConfigured: boolean;
    ollamaConfigured?: boolean;
  }) {
    this.state = {
      gemini: this.createInitial('gemini', configured.geminiConfigured),
      groq: this.createInitial('groq', configured.groqConfigured),
      ollama: this.createInitial('ollama', configured.ollamaConfigured ?? true),
    };
  }

  private createInitial(provider: ProviderId, configured: boolean): ProviderQuotaInfo {
    return {
      provider,
      available: configured,
      exhausted: false,
      cooldownUntilMs: null,
      consecutiveErrors: 0,
      lastError: configured ? null : `${provider.toUpperCase()} API key is not configured.`,
      lastErrorCategory: configured ? null : 'auth_error',
      remainingRequests: null,
      limitRequests: null,
      remainingTokens: null,
      limitTokens: null,
      resetRequests: null,
      resetTokens: null,
      sessionTokensUsed: 0,
    };
  }

  public setConfigured(provider: ProviderId, configured: boolean): void {
    const entry = this.state[provider];
    entry.available = configured;
    if (!configured) {
      entry.lastError = `${provider.toUpperCase()} API key is not configured.`;
      entry.lastErrorCategory = 'auth_error';
    } else if (entry.lastErrorCategory === 'auth_error') {
      entry.lastError = null;
      entry.lastErrorCategory = null;
    }
  }

  public isUsable(provider: ProviderId, nowMs: number = Date.now()): boolean {
    const entry = this.state[provider];
    if (!entry.available || entry.exhausted) return false;
    if (entry.cooldownUntilMs !== null && nowMs < entry.cooldownUntilMs) {
      return false;
    }
    if (entry.cooldownUntilMs !== null && nowMs >= entry.cooldownUntilMs) {
      entry.cooldownUntilMs = null;
    }
    return true;
  }

  public computeBackoffMs(consecutiveErrors: number, retryAfterMs: number | null): number {
    if (retryAfterMs !== null && retryAfterMs > 0) {
      return retryAfterMs;
    }
    const base = 1500;
    const exp = Math.min(60_000, base * Math.pow(2, Math.max(0, consecutiveErrors - 1)));
    return exp;
  }

  public recordSuccess(provider: ProviderId, tokensUsed = 0): void {
    const entry = this.state[provider];
    entry.consecutiveErrors = 0;
    entry.cooldownUntilMs = null;
    entry.exhausted = false;
    entry.lastError = null;
    entry.lastErrorCategory = null;
    if (tokensUsed > 0) {
      entry.sessionTokensUsed += tokensUsed;
    }
  }

  public recordError(provider: ProviderId, err: unknown, nowMs: number = Date.now()): ClassifiedError {
    const classified = classifyProviderError(err);
    const entry = this.state[provider];
    entry.consecutiveErrors += 1;
    entry.lastError = classified.message;
    entry.lastErrorCategory = classified.category;

    if (classified.category === 'auth_error' || classified.category === 'model_unavailable') {
      entry.available = false;
    } else if (classified.category === 'quota_exhausted') {
      entry.exhausted = true;
      entry.cooldownUntilMs = nowMs + (classified.retryAfterMs ?? 15 * 60_000);
    } else if (classified.category === 'rate_limited') {
      const backoff = this.computeBackoffMs(entry.consecutiveErrors, classified.retryAfterMs);
      entry.cooldownUntilMs = nowMs + backoff;
    } else if (entry.consecutiveErrors >= 3) {
      entry.cooldownUntilMs = nowMs + this.computeBackoffMs(entry.consecutiveErrors, null);
    }

    return classified;
  }

  public updateFromHeaders(provider: ProviderId, headers: Headers | Record<string, string | undefined> | null | undefined): void {
    if (!headers) return;
    const getHeader = (name: string): string | null => {
      if (headers instanceof Headers) return headers.get(name);
      return headers[name] ?? headers[name.toLowerCase()] ?? null;
    };

    const entry = this.state[provider];
    const remReq = getHeader('x-ratelimit-remaining-requests');
    const limReq = getHeader('x-ratelimit-limit-requests');
    const remTok = getHeader('x-ratelimit-remaining-tokens');
    const limTok = getHeader('x-ratelimit-limit-tokens');
    const resetReq = getHeader('x-ratelimit-reset-requests');
    const resetTok = getHeader('x-ratelimit-reset-tokens');

    if (remReq !== null && !Number.isNaN(Number(remReq))) entry.remainingRequests = Number(remReq);
    if (limReq !== null && !Number.isNaN(Number(limReq))) entry.limitRequests = Number(limReq);
    if (remTok !== null && !Number.isNaN(Number(remTok))) entry.remainingTokens = Number(remTok);
    if (limTok !== null && !Number.isNaN(Number(limTok))) entry.limitTokens = Number(limTok);
    if (resetReq !== null) entry.resetRequests = resetReq;
    if (resetTok !== null) entry.resetTokens = resetTok;

    if (entry.remainingRequests === 0 || entry.remainingTokens === 0) {
      entry.cooldownUntilMs = Date.now() + 15_000;
    }
  }

  public getSnapshot(): Record<ProviderId, ProviderQuotaInfo> {
    return {
      gemini: { ...this.state.gemini },
      groq: { ...this.state.groq },
      ollama: { ...this.state.ollama },
    };
  }
}
