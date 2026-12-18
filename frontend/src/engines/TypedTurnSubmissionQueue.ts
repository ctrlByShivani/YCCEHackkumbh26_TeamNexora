export type TypedTurnSubmissionDecision =
  | { type: 'send'; text: string }
  | { type: 'interrupt' }
  | { type: 'queued' };

export class TypedTurnSubmissionQueue {
  private awaitingInterruptAck = false;
  private interruptRequestStarted = false;
  private pendingText: string | null = null;
  private interruptAckTimer: ReturnType<typeof setTimeout> | null = null;

  public submit(text: string, responseNeedsCancellation: boolean): TypedTurnSubmissionDecision {
    const clean = text.trim();
    if (!clean) return { type: 'queued' };

    if (this.awaitingInterruptAck) {
      this.pendingText = clean;
      return { type: 'queued' };
    }

    if (responseNeedsCancellation) {
      this.awaitingInterruptAck = true;
      this.pendingText = clean;
      return { type: 'interrupt' };
    }

    return { type: 'send', text: clean };
  }

  public noteInterruptStarted(): void {
    this.awaitingInterruptAck = true;
    this.interruptRequestStarted = true;
  }

  public acknowledgeInterrupt(): string | null {
    if (!this.awaitingInterruptAck) return null;
    this.clearInterruptAckTimeout();
    this.awaitingInterruptAck = false;
    this.interruptRequestStarted = false;
    const text = this.pendingText;
    this.pendingText = null;
    return text;
  }

  public isAwaitingInterruptAck(): boolean {
    return this.awaitingInterruptAck;
  }

  public isInterruptRequestStarted(): boolean {
    return this.interruptRequestStarted;
  }

  public startInterruptAckTimeout(timeoutMs: number, onTimeout: () => void): void {
    this.clearInterruptAckTimeout();
    this.interruptAckTimer = setTimeout(() => {
      this.interruptAckTimer = null;
      if (this.awaitingInterruptAck) onTimeout();
    }, timeoutMs);
  }

  public clearInterruptAckTimeout(): void {
    if (this.interruptAckTimer !== null) {
      clearTimeout(this.interruptAckTimer);
      this.interruptAckTimer = null;
    }
  }

  public clear(): void {
    this.clearInterruptAckTimeout();
    this.awaitingInterruptAck = false;
    this.interruptRequestStarted = false;
    this.pendingText = null;
  }
}
