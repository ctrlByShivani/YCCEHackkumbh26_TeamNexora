export interface EndpointConfig {
  shortPauseMs: number; // default 300
  normalEndpointMs: number; // default 500
  uncertainEndpointMs: number; // default 900
  extendedThinkingPauseMs: number; // default 1500
}

export interface EndpointDecision {
  shouldEndTurn: boolean;
  targetSilenceMs: number;
  silenceElapsedMs: number;
  speechElapsedMs: number;
  reason: 'thinking_pause' | 'incomplete_clause' | 'short_utterance' | 'complete_question' | 'normal';
}

const FILLER_TAIL_REGEX =
  /(?:\.\.\.|…|\b(?:um+|uh+|er+m*|hm+m*|like|so|well|actually|basically|matlab|yani|म्हणजे|अं+))\s*$/i;

const INCOMPLETE_CLAUSE_TAIL_REGEX =
  /\b(?:and|or|but|because|since|if|when|while|with|about|from|into|for|of|to|the|a|an|explain|calculate|आणि|किंवा|पण|कारण|और|या|लेकिन|क्योंकि)\s*$/i;

const COMPLETE_QUESTION_REGEX =
  /(?:[?।!]$)|^(?:what|who|where|when|why|how|which|define|solve|calculate|convert)\b.{6,}[a-z0-9]$/i;

export class AdaptiveEndpointDetector {
  private cfg: EndpointConfig;
  private active = false;
  private speechDurationMs = 0;
  private silenceDurationMs = 0;
  private interimTranscript = '';

  constructor(config: Partial<EndpointConfig> = {}) {
    this.cfg = {
      shortPauseMs: config.shortPauseMs ?? 300,
      normalEndpointMs: config.normalEndpointMs ?? 500,
      uncertainEndpointMs: config.uncertainEndpointMs ?? 900,
      extendedThinkingPauseMs: config.extendedThinkingPauseMs ?? 1500,
    };
  }

  public updateConfig(patch: Partial<EndpointConfig>): void {
    this.cfg = { ...this.cfg, ...patch };
  }

  public beginUtterance(): void {
    this.active = true;
    this.speechDurationMs = 0;
    this.silenceDurationMs = 0;
    this.interimTranscript = '';
  }

  public setInterimTranscript(text: string): void {
    this.interimTranscript = text.trim();
  }

  public update(isSpeechFrame: boolean, frameDurationMs = 32): EndpointDecision {
    if (!this.active) {
      return {
        shouldEndTurn: false,
        targetSilenceMs: this.cfg.normalEndpointMs,
        silenceElapsedMs: 0,
        speechElapsedMs: 0,
        reason: 'normal',
      };
    }

    if (isSpeechFrame) {
      this.speechDurationMs += frameDurationMs;
      this.silenceDurationMs = 0;
      return {
        shouldEndTurn: false,
        targetSilenceMs: this.cfg.normalEndpointMs,
        silenceElapsedMs: 0,
        speechElapsedMs: this.speechDurationMs,
        reason: 'normal',
      };
    }

    this.silenceDurationMs += frameDurationMs;
    const { targetSilenceMs, reason } = this.computeAdaptiveSilenceThreshold();
    const shouldEndTurn = this.silenceDurationMs >= targetSilenceMs;

    return {
      shouldEndTurn,
      targetSilenceMs,
      silenceElapsedMs: this.silenceDurationMs,
      speechElapsedMs: this.speechDurationMs,
      reason,
    };
  }

  public computeAdaptiveSilenceThreshold(): {
    targetSilenceMs: number;
    reason: EndpointDecision['reason'];
  } {
    const transcript = this.interimTranscript;

    if (transcript && FILLER_TAIL_REGEX.test(transcript)) {
      return {
        targetSilenceMs: this.cfg.extendedThinkingPauseMs,
        reason: 'thinking_pause',
      };
    }

    if (transcript && INCOMPLETE_CLAUSE_TAIL_REGEX.test(transcript)) {
      return {
        targetSilenceMs: Math.max(this.cfg.uncertainEndpointMs, 1100),
        reason: 'incomplete_clause',
      };
    }

    if (
      transcript &&
      this.speechDurationMs >= 500 &&
      COMPLETE_QUESTION_REGEX.test(transcript)
    ) {
      return {
        targetSilenceMs: Math.max(this.cfg.shortPauseMs, Math.min(420, this.cfg.normalEndpointMs)),
        reason: 'complete_question',
      };
    }

    if (this.speechDurationMs < 450) {
      return {
        targetSilenceMs: this.cfg.uncertainEndpointMs,
        reason: 'short_utterance',
      };
    }

    return {
      targetSilenceMs: this.cfg.normalEndpointMs,
      reason: 'normal',
    };
  }

  public reset(): void {
    this.active = false;
    this.speechDurationMs = 0;
    this.silenceDurationMs = 0;
    this.interimTranscript = '';
  }

  public isActive(): boolean {
    return this.active;
  }
}
