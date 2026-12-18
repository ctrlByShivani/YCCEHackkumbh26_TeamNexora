import { describe, expect, it } from 'vitest';
import { ConversationService } from '../services/ConversationService.js';
import { SentenceChunker } from '../utils/sentenceChunker.js';
import { encodePcm16ToWav } from '../utils/wav.js';

describe('ConversationService & Streaming Utilities', () => {
  it('records only the played portion when a tutor response is interrupted', () => {
    const conv = new ConversationService();
    conv.addStudentTurn('q1', 'What is photosynthesis?');
    conv.recordTutorTurn({
      id: 'r1',
      playedText: 'Photosynthesis is how plants turn sunlight into food.',
      fullGeneratedText:
        'Photosynthesis is how plants turn sunlight into food. Chlorophyll absorbs red and blue wavelengths...',
      wasInterrupted: true,
    });

    const turns = conv.getTurns();
    expect(turns).toHaveLength(2);
    expect(turns[1]?.wasInterrupted).toBe(true);
    expect(turns[1]?.text).toContain('Photosynthesis is how plants turn sunlight into food.');
    expect(turns[1]?.text).not.toContain('Chlorophyll absorbs');
    expect(conv.getLastInterruptedPoint()).toContain('turn sunlight into food.');
  });

  it('compacts bounded conversation history and resets cleanly', () => {
    const conv = new ConversationService({ maxRecentTurns: 4 });
    for (let i = 0; i < 10; i++) {
      conv.addStudentTurn(`s_${i}`, `Question ${i}`);
    }
    expect(conv.getTurns().length).toBeLessThanOrEqual(4);
    expect(conv.getContextSummary()).toContain('Earlier summary:');

    conv.reset();
    expect(conv.getTurns()).toHaveLength(0);
    expect(conv.getContextSummary()).toBe('');
  });

  it('chunks sentences incrementally without splitting decimals or abbreviations', () => {
    const chunker = new SentenceChunker({ minClauseLength: 30 });
    const out: string[] = [];

    for (const tok of [
      'Gravity ',
      'on Earth ',
      'is 9.8 ',
      'm/s^2, e.g. ',
      'when an apple ',
      'falls down. ',
      'Next let ',
      'us check momentum!',
    ]) {
      out.push(...chunker.push(tok));
    }
    const tail = chunker.flush();
    if (tail) out.push(tail);

    expect(out.some((c) => c.includes('9.8'))).toBe(true);
    expect(out.find((c) => c.endsWith('9.'))).toBeUndefined();
    expect(out.join(' ')).toContain('momentum!');
  });

  it('encodes 16kHz mono PCM16 into a valid RIFF WAV buffer', () => {
    const pcm = Buffer.alloc(3200);
    const wav = encodePcm16ToWav([pcm], 16000, 1);
    expect(wav.toString('ascii', 0, 4)).toBe('RIFF');
    expect(wav.toString('ascii', 8, 12)).toBe('WAVE');
    expect(wav.readUInt32LE(24)).toBe(16000);
    expect(wav.byteLength).toBe(44 + 3200);
  });
});
