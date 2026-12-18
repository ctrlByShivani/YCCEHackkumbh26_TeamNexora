import { describe, expect, it } from 'vitest';
import { ConversationStateMachine } from '../engines/ConversationState';
import { AdaptiveEndpointDetector } from '../engines/EndpointDetector';

describe('AdaptiveEndpointDetector (Intelligent Sentence Completion)', () => {
  it('waits longer through natural filler/thinking pauses like "umm..."', () => {
    const detector = new AdaptiveEndpointDetector({
      shortPauseMs: 300,
      normalEndpointMs: 500,
      uncertainEndpointMs: 900,
      extendedThinkingPauseMs: 1500,
    });

    detector.beginUtterance();
    // 800ms of speech
    for (let i = 0; i < 25; i++) {
      detector.update(true, 32);
    }
    detector.setInterimTranscript("Explain Newton's second law... umm");

    // 700ms pause (~22 frames of 32ms) must NOT trigger early endpoint!
    let ended = false;
    for (let i = 0; i < 22; i++) {
      const dec = detector.update(false, 32);
      if (dec.shouldEndTurn) ended = true;
    }
    expect(ended).toBe(false);

    // Student finishes sentence
    for (let i = 0; i < 15; i++) {
      detector.update(true, 32);
    }
    detector.setInterimTranscript("Explain Newton's second law with a real-life example?");

    // Now ~450ms pause triggers clean endpoint!
    let finalDecision = detector.update(false, 32);
    for (let i = 0; i < 15; i++) {
      finalDecision = detector.update(false, 32);
      if (finalDecision.shouldEndTurn) break;
    }
    expect(finalDecision.shouldEndTurn).toBe(true);
    expect(finalDecision.reason).toBe('complete_question');
  });

  it('finalizes short complete questions quickly without extended delay', () => {
    const detector = new AdaptiveEndpointDetector();
    detector.beginUtterance();
    for (let i = 0; i < 18; i++) detector.update(true, 32); // 576ms speech
    detector.setInterimTranscript('What is photosynthesis?');

    let endedAtMs = 0;
    for (let i = 0; i < 20; i++) {
      const d = detector.update(false, 32);
      if (d.shouldEndTurn) {
        endedAtMs = d.silenceElapsedMs;
        break;
      }
    }
    expect(endedAtMs).toBeGreaterThan(0);
    expect(endedAtMs).toBeLessThanOrEqual(450);
  });
});

describe('ConversationStateMachine', () => {
  it('enforces valid duplex state transitions and rejects invalid jumps', () => {
    const sm = new ConversationStateMachine();
    expect(sm.getState()).toBe('IDLE');

    // Invalid jump IDLE -> SPEAKING rejected
    expect(sm.transition('SPEAKING')).toBe(false);
    expect(sm.getState()).toBe('IDLE');

    // Valid full-duplex cycle
    expect(sm.transition('CONNECTING')).toBe(true);
    expect(sm.transition('LISTENING')).toBe(true);
    expect(sm.transition('PROCESSING')).toBe(true);
    expect(sm.transition('SPEAKING')).toBe(true);
    expect(sm.transition('INTERRUPTED')).toBe(true);
    expect(sm.transition('LISTENING')).toBe(true);
  });
});
