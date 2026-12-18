/**
 * Incremental sentence & grammatically-safe clause chunker for streaming LLM output to TTS.
 * Starts speech synthesis on the first meaningful phrase without splitting decimals (e.g. 9.8)
 * or common abbreviations (e.g., Dr., Mr., vs., e.g.).
 */
export class SentenceChunker {
  private buffer = '';
  private readonly minClauseLength: number;
  private readonly maxBufferLength: number;

  constructor(options: { minClauseLength?: number; maxBufferLength?: number } = {}) {
    this.minClauseLength = options.minClauseLength ?? 36;
    this.maxBufferLength = options.maxBufferLength ?? 220;
  }

  public push(token: string): string[] {
    if (!token) return [];
    this.buffer += token;
    const chunks: string[] = [];

    while (true) {
      const splitIdx = this.findSafeBoundary(this.buffer);
      if (splitIdx === -1) break;

      const head = this.buffer.slice(0, splitIdx).trim();
      this.buffer = this.buffer.slice(splitIdx).trimStart();
      if (head.length > 0) {
        chunks.push(head);
      }
    }

    return chunks;
  }

  public flush(): string | null {
    const rest = this.buffer.trim();
    this.buffer = '';
    return rest.length > 0 ? rest : null;
  }

  public reset(): void {
    this.buffer = '';
  }

  private findSafeBoundary(text: string): number {
    if (text.length < 12) return -1;

    // 1. Check newline boundaries
    const nlIdx = text.indexOf('\n');
    if (nlIdx >= 8) {
      return nlIdx + 1;
    }

    // 2. Check sentence-ending punctuation followed by whitespace (avoid decimals like 3.14 or "e.g.")
    for (let i = 0; i < text.length - 1; i++) {
      const ch = text[i];
      const next = text[i + 1];

      const isEndPunct = ch === '!' || ch === '?' || ch === '।' || ch === '॥';
      const isPeriodEnd = ch === '.' && this.isSafePeriodBoundary(text, i);

      if ((isEndPunct || isPeriodEnd) && /\s/.test(next)) {
        if (i + 1 >= 10) {
          return i + 1;
        }
      }
    }

    // 3. Check clause delimiters (, ; :) once buffer is comfortably long
    if (text.length >= this.minClauseLength) {
      for (let i = this.minClauseLength - 1; i < text.length - 1; i++) {
        const ch = text[i];
        const next = text[i + 1];
        if ((ch === ',' || ch === ';' || ch === ':') && /\s/.test(next)) {
          return i + 1;
        }
      }
    }

    // 4. Hard safety split on whitespace if buffer gets overly long without punctuation
    if (text.length >= this.maxBufferLength) {
      const lastSpace = text.lastIndexOf(' ', this.maxBufferLength);
      if (lastSpace > 20) {
        return lastSpace + 1;
      }
    }

    return -1;
  }

  private isSafePeriodBoundary(text: string, idx: number): boolean {
    const prev = idx > 0 ? text[idx - 1] : '';
    const after = idx + 1 < text.length ? text[idx + 1] : '';

    // Decimal like 9.8
    if (/\d/.test(prev) && /\d/.test(after)) return false;
    // Numbered list prefix like "1. " at start
    if (/^\s*\d{1,2}\.$/.test(text.slice(0, idx + 1))) return false;

    const prefix = text.slice(Math.max(0, idx - 5), idx + 1).toLowerCase();
    if (/(mr\.|mrs\.|ms\.|dr\.|prof\.|vs\.|e\.g\.|i\.e\.|etc\.)$/.test(prefix)) {
      return false;
    }

    return true;
  }
}
