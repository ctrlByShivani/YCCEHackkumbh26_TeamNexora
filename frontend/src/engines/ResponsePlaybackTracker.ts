export interface ResponsePlaybackCommit {
  responseId: string;
  generationId: number;
  playedText: string;
  fullGeneratedText: string;
  shouldCommit: boolean;
}

interface ResponseState {
  generationId: number;
  generatedText: string;
  playedChunks: string[];
  playedAllGeneratedText: boolean;
  generationComplete: boolean;
  playbackComplete: boolean;
}

export class ResponsePlaybackTracker {
  private responses = new Map<string, ResponseState>();
  private committedResponseIds = new Set<string>();

  public setGeneratedText(responseId: string, generationId: number, text: string): void {
    const state = this.getOrCreate(responseId, generationId);
    if (state) state.generatedText = text;
  }

  public recordPlayedChunk(responseId: string, generationId: number, text: string): void {
    const state = this.getOrCreate(responseId, generationId);
    const clean = text.trim();
    if (state && clean) state.playedChunks.push(clean);
  }

  public markGenerationComplete(
    responseId: string,
    generationId: number,
    generatedText: string
  ): ResponsePlaybackCommit | null {
    const state = this.getOrCreate(responseId, generationId);
    if (!state) return null;
    if (generatedText.trim()) state.generatedText = generatedText;
    state.generationComplete = true;
    return this.finalizeIfReady(responseId, state);
  }

  public markPlaybackComplete(
    responseId: string,
    generationId: number,
    playedAllGeneratedText = false
  ): ResponsePlaybackCommit | null {
    const state = this.getOrCreate(responseId, generationId);
    if (!state) return null;
    state.playbackComplete = true;
    state.playedAllGeneratedText ||= playedAllGeneratedText;
    return this.finalizeIfReady(responseId, state);
  }

  public markInterrupted(
    responseId: string,
    generationId: number
  ): ResponsePlaybackCommit | null {
    if (this.committedResponseIds.has(responseId)) return null;
    const state = this.getOrCreate(responseId, generationId);
    if (!state) return null;
    this.committedResponseIds.add(responseId);
    this.responses.delete(responseId);
    return {
      responseId,
      generationId,
      playedText: this.getPlayedText(state),
      fullGeneratedText: state.generatedText,
      shouldCommit: Boolean(this.getPlayedText(state)),
    };
  }

  public isCommitted(responseId: string): boolean {
    return this.committedResponseIds.has(responseId);
  }

  public clear(): void {
    this.responses.clear();
    this.committedResponseIds.clear();
  }

  private getOrCreate(responseId: string, generationId: number): ResponseState | null {
    if (this.committedResponseIds.has(responseId)) return null;

    const existing = this.responses.get(responseId);
    if (existing) {
      return existing.generationId === generationId ? existing : null;
    }

    const state: ResponseState = {
      generationId,
      generatedText: '',
      playedChunks: [],
      playedAllGeneratedText: false,
      generationComplete: false,
      playbackComplete: false,
    };
    this.responses.set(responseId, state);
    return state;
  }

  private finalizeIfReady(
    responseId: string,
    state: ResponseState
  ): ResponsePlaybackCommit | null {
    if (!state.generationComplete || !state.playbackComplete) return null;

    this.committedResponseIds.add(responseId);
    this.responses.delete(responseId);
    const playedText = state.playedAllGeneratedText
      ? state.generatedText.trim()
      : this.getPlayedText(state);
    return {
      responseId,
      generationId: state.generationId,
      playedText,
      fullGeneratedText: state.generatedText,
      shouldCommit: Boolean(playedText),
    };
  }

  private getPlayedText(state: ResponseState): string {
    return state.playedChunks.join(' ');
  }
}
