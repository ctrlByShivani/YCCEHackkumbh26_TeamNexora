import type { TutorState } from '../types/tutor';

const ALLOWED_TRANSITIONS: Record<TutorState, ReadonlySet<TutorState>> = {
  IDLE: new Set(['CONNECTING', 'ERROR', 'DISCONNECTED']),
  CONNECTING: new Set([
    'LISTENING',
    'MUTED',
    'RECONNECTING',
    'SWITCHING_PROVIDER',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  LISTENING: new Set([
    'PROCESSING',
    'SPEAKING',
    'MUTED',
    'INTERRUPTED',
    'RECONNECTING',
    'SWITCHING_PROVIDER',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  PROCESSING: new Set([
    'SPEAKING',
    'INTERRUPTED',
    'LISTENING',
    'MUTED',
    'RECONNECTING',
    'SWITCHING_PROVIDER',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  SPEAKING: new Set([
    'INTERRUPTED',
    'LISTENING',
    'MUTED',
    'RECONNECTING',
    'SWITCHING_PROVIDER',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  INTERRUPTED: new Set([
    'LISTENING',
    'PROCESSING',
    'MUTED',
    'RECONNECTING',
    'SWITCHING_PROVIDER',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  RECONNECTING: new Set([
    'LISTENING',
    'MUTED',
    'SWITCHING_PROVIDER',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  SWITCHING_PROVIDER: new Set([
    'LISTENING',
    'MUTED',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  MUTED: new Set([
    'LISTENING',
    'PROCESSING',
    'SPEAKING',
    'RECONNECTING',
    'SWITCHING_PROVIDER',
    'RATE_LIMITED',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  RATE_LIMITED: new Set([
    'CONNECTING',
    'LISTENING',
    'SWITCHING_PROVIDER',
    'ERROR',
    'DISCONNECTED',
    'IDLE',
  ]),
  ERROR: new Set([
    'IDLE',
    'CONNECTING',
    'LISTENING',
    'RECONNECTING',
    'SWITCHING_PROVIDER',
    'DISCONNECTED',
  ]),
  DISCONNECTED: new Set(['IDLE', 'CONNECTING', 'RECONNECTING', 'ERROR']),
};

export class ConversationStateMachine {
  private state: TutorState = 'IDLE';
  private listeners = new Set<(next: TutorState, prev: TutorState) => void>();

  public getState(): TutorState {
    return this.state;
  }

  public canTransition(next: TutorState): boolean {
    if (next === this.state) return true;
    return ALLOWED_TRANSITIONS[this.state].has(next);
  }

  public transition(next: TutorState): boolean {
    if (next === this.state) return true;
    if (!this.canTransition(next)) {
      return false;
    }
    const prev = this.state;
    this.state = next;
    for (const listener of this.listeners) {
      listener(next, prev);
    }
    return true;
  }

  public forceReset(): void {
    const prev = this.state;
    this.state = 'IDLE';
    if (prev !== 'IDLE') {
      for (const listener of this.listeners) {
        listener('IDLE', prev);
      }
    }
  }

  public onChange(listener: (next: TutorState, prev: TutorState) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
}
