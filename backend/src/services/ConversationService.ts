import type { EducationLevel, LanguagePreference } from '../prompts/tutorSystemPrompt.js';

export interface ConversationTurn {
  id: string;
  role: 'student' | 'tutor';
  text: string;
  fullGeneratedText?: string;
  wasInterrupted: boolean;
  timestampMs: number;
}

export interface ConversationMetadata {
  language: LanguagePreference;
  level: EducationLevel;
  subject: string;
}

export class ConversationService {
  private turns: ConversationTurn[] = [];
  private compressedSummary = '';
  private lastInterruptedPoint = '';
  private metadata: ConversationMetadata;
  private readonly maxRecentTurns: number;

  constructor(options: { metadata?: Partial<ConversationMetadata>; maxRecentTurns?: number } = {}) {
    this.metadata = {
      language: options.metadata?.language ?? 'auto',
      level: options.metadata?.level ?? 'general',
      subject: options.metadata?.subject ?? '',
    };
    this.maxRecentTurns = options.maxRecentTurns ?? 16;
  }

  public updateMetadata(patch: Partial<ConversationMetadata>): void {
    this.metadata = {
      ...this.metadata,
      ...patch,
    };
  }

  public getMetadata(): ConversationMetadata {
    return { ...this.metadata };
  }

  public addStudentTurn(id: string, text: string): void {
    const clean = text.trim();
    if (!clean) return;
    this.turns.push({
      id,
      role: 'student',
      text: clean,
      wasInterrupted: false,
      timestampMs: Date.now(),
    });
    this.compactIfNeeded();
  }

  /**
   * Records a tutor response. If interrupted mid-speech, preserves only the portion
   * actually heard/played by the student so the model does not assume unplayed text was heard.
   */
  public recordTutorTurn(params: {
    id: string;
    playedText: string;
    fullGeneratedText?: string;
    wasInterrupted: boolean;
  }): void {
    const played = params.playedText.trim();
    const generated = (params.fullGeneratedText ?? played).trim();
    if (!played && !generated) return;

    if (params.wasInterrupted) {
      const effectivePlayed = played || generated.slice(0, Math.min(80, generated.length));
      this.lastInterruptedPoint = effectivePlayed.slice(-160);
      this.turns.push({
        id: params.id,
        role: 'tutor',
        text: `${effectivePlayed} [interrupted by student]`,
        fullGeneratedText: generated,
        wasInterrupted: true,
        timestampMs: Date.now(),
      });
    } else {
      this.lastInterruptedPoint = '';
      this.turns.push({
        id: params.id,
        role: 'tutor',
        text: played || generated,
        fullGeneratedText: generated,
        wasInterrupted: false,
        timestampMs: Date.now(),
      });
    }

    this.compactIfNeeded();
  }

  public getTurns(): ConversationTurn[] {
    return [...this.turns];
  }

  public getLastInterruptedPoint(): string {
    return this.lastInterruptedPoint;
  }

  public getContextSummary(): string {
    const recentLines = this.turns
      .slice(-8)
      .map((t) => `${t.role === 'student' ? 'Student' : 'Tutor'}: ${t.text}`);

    const segments: string[] = [];
    if (this.compressedSummary) {
      segments.push(`Earlier summary: ${this.compressedSummary}`);
    }
    if (recentLines.length > 0) {
      segments.push(recentLines.join('\n'));
    }
    return segments.join('\n\n');
  }

  public toChatMessages(): Array<{ role: 'user' | 'assistant'; content: string }> {
    const messages: Array<{ role: 'user' | 'assistant'; content: string }> = [];
    if (this.compressedSummary) {
      messages.push({
        role: 'user',
        content: `[Earlier session context summary]: ${this.compressedSummary}`,
      });
    }
    for (const turn of this.turns) {
      messages.push({
        role: turn.role === 'student' ? 'user' : 'assistant',
        content: turn.text,
      });
    }
    return messages;
  }

  private compactIfNeeded(): void {
    if (this.turns.length <= this.maxRecentTurns) return;

    const overflow = this.turns.length - this.maxRecentTurns;
    const evicted = this.turns.splice(0, overflow);
    const snippets = evicted.map(
      (t) => `${t.role === 'student' ? 'S' : 'T'}: ${t.text.slice(0, 120)}`
    );

    const combined = [this.compressedSummary, ...snippets].filter(Boolean).join(' | ');
    // Keep summary bounded so free-tier TPM limits are never bloated
    this.compressedSummary = combined.length > 1200 ? combined.slice(-1200) : combined;
  }

  public reset(): void {
    this.turns = [];
    this.compressedSummary = '';
    this.lastInterruptedPoint = '';
  }
}
