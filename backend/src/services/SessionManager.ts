import crypto from 'node:crypto';
import type { WebSocket } from 'ws';
import type { AppConfig } from '../config/env.js';
import { ProviderRouter, type RouterEvent } from '../providers/ProviderRouter.js';
import type { SessionSettings } from '../providers/types.js';
import { ConversationService } from './ConversationService.js';
import type { QuotaManager } from './QuotaManager.js';
import type { TutorToolExecutor } from '../tools/toolExecutor.js';
import {
  clientControlMessageSchema,
  decodeClientAudioFrame,
  encodeServerAudioFrame,
  type ClientControlMessage,
} from '../websocket/protocol.js';

interface ActiveSession {
  id: string;
  ws: WebSocket;
  conversation: ConversationService;
  router: ProviderRouter;
  settings: SessionSettings;
  clientGenerationId: number;
  startedAtMs: number;
  durationTimer: NodeJS.Timeout;
  unsubscribe: () => void;
  committedResponses: Set<string>;
}

export class SessionManager {
  private sessions = new Map<string, ActiveSession>();

  constructor(
    private readonly cfg: AppConfig,
    private readonly quota: QuotaManager,
    private readonly tools: TutorToolExecutor
  ) {}

  public getActiveCount(): number {
    return this.sessions.size;
  }

  public canAcceptSession(): boolean {
    return this.sessions.size < this.cfg.MAX_CONCURRENT_SESSIONS;
  }

  public createSession(ws: WebSocket): string | null {
    if (!this.canAcceptSession()) {
      return null;
    }

    const sessionId = crypto.randomUUID();
    const defaultSettings: SessionSettings = {
      language: 'auto',
      level: 'general',
      subject: '',
      providerMode: 'ollama-only',
      voiceName: this.cfg.GEMINI_LIVE_VOICE || 'Aoede',
    };

    const conversation = new ConversationService({
      metadata: {
        language: defaultSettings.language,
        level: defaultSettings.level,
        subject: defaultSettings.subject,
      },
    });

    const router = new ProviderRouter(
      this.cfg,
      conversation,
      this.quota,
      this.tools,
      defaultSettings
    );

    const maxDurationMs = this.cfg.MAX_SESSION_DURATION_MINUTES * 60_000;
    const durationTimer = setTimeout(() => {
      this.sendJson(ws, {
        type: 'session_limit_reached',
        message: `Maximum session duration (${this.cfg.MAX_SESSION_DURATION_MINUTES} minutes) reached.`,
      });
      void this.destroySession(sessionId, 1000, 'Session duration limit reached');
    }, maxDurationMs);

    const session: ActiveSession = {
      id: sessionId,
      ws,
      conversation,
      router,
      settings: defaultSettings,
      clientGenerationId: 0,
      startedAtMs: Date.now(),
      durationTimer,
      unsubscribe: () => {},
      committedResponses: new Set(),
    };

    session.unsubscribe = router.onEvent((event) => {
      this.handleRouterEvent(session, event);
    });

    this.sessions.set(sessionId, session);

    this.sendJson(ws, {
      type: 'session_created',
      sessionId,
      maxDurationMinutes: this.cfg.MAX_SESSION_DURATION_MINUTES,
      quota: this.quota.getSnapshot(),
      configDefaults: {
        vadSpeechThreshold: this.cfg.VAD_SPEECH_THRESHOLD,
        vadNegativeThreshold: this.cfg.VAD_NEGATIVE_THRESHOLD,
        vadMinSpeechMs: this.cfg.VAD_MIN_SPEECH_MS,
        vadPreRollMs: this.cfg.VAD_PRE_ROLL_MS,
        vadEndpointMs: this.cfg.VAD_ENDPOINT_MS,
        noiseCancellation: this.cfg.ENABLE_NOISE_CANCELLATION,
        speakerVerification: this.cfg.ENABLE_SPEAKER_VERIFICATION,
      },
    });

    return sessionId;
  }

  public async handleIncomingMessage(
    sessionId: string,
    raw: Buffer | ArrayBuffer | Buffer[],
    isBinary: boolean
  ): Promise<void> {
    const session = this.sessions.get(sessionId);
    if (!session) return;

    const buf = Array.isArray(raw)
      ? Buffer.concat(raw)
      : Buffer.isBuffer(raw)
        ? raw
        : Buffer.from(raw);

    if (isBinary) {
      if (buf.byteLength > this.cfg.MAX_AUDIO_FRAME_BYTES) {
        this.sendJson(session.ws, {
          type: 'error',
          code: 'AUDIO_FRAME_TOO_LARGE',
          message: `Audio frame exceeded limit (${this.cfg.MAX_AUDIO_FRAME_BYTES} bytes).`,
        });
        return;
      }
      const decoded = decodeClientAudioFrame(buf);
      if (!decoded) return;
      if (decoded.generationId < session.clientGenerationId) {
        // Drop audio belonging to an invalidated turn
        return;
      }
      const arrayBuf = decoded.pcm.buffer.slice(
        decoded.pcm.byteOffset,
        decoded.pcm.byteOffset + decoded.pcm.byteLength
      ) as ArrayBuffer;
      session.router.sendAudio(arrayBuf);
      return;
    }

    let parsedJson: unknown;
    try {
      parsedJson = JSON.parse(buf.toString('utf8'));
    } catch {
      this.sendJson(session.ws, {
        type: 'error',
        code: 'INVALID_JSON',
        message: 'Malformed WebSocket JSON message.',
      });
      return;
    }

    const validated = clientControlMessageSchema.safeParse(parsedJson);
    if (!validated.success) {
      this.sendJson(session.ws, {
        type: 'error',
        code: 'INVALID_MESSAGE',
        message: validated.error.issues.map((i) => i.message).join('; '),
      });
      return;
    }

    await this.dispatchControlMessage(session, validated.data);
  }

  private async dispatchControlMessage(
    session: ActiveSession,
    msg: ClientControlMessage
  ): Promise<void> {
    switch (msg.type) {
      case 'ping': {
        this.sendJson(session.ws, {
          type: 'pong',
          clientTs: msg.clientTs,
          serverTs: Date.now(),
        });
        break;
      }

      case 'start_session': {
        if (msg.settings) {
          session.settings = { ...session.settings, ...msg.settings };
          await session.router.updateSettings(session.settings);
        }
        try {
          const activeProvider = await session.router.connect();
          const status = session.router.getStatus();
          this.sendJson(session.ws, {
            type: 'provider_ready',
            provider: activeProvider,
            model: status?.model ?? '',
            quota: this.quota.getSnapshot(),
          });
        } catch (err) {
          this.sendJson(session.ws, {
            type: 'error',
            code: 'PROVIDER_CONNECT_FAILED',
            message: err instanceof Error ? err.message : 'Failed to connect AI provider.',
            quota: this.quota.getSnapshot(),
          });
        }
        break;
      }

      case 'update_settings': {
        session.settings = { ...session.settings, ...msg.settings };
        await session.router.updateSettings(session.settings);
        this.sendJson(session.ws, {
          type: 'settings_updated',
          settings: session.settings,
        });
        break;
      }

      case 'audio_stream_end': {
        if (
          msg.generationId !== undefined &&
          msg.generationId < session.clientGenerationId
        ) {
          return;
        }
        session.router.sendAudioStreamEnd();
        break;
      }

      case 'interrupt': {
        session.clientGenerationId += 1;
        await session.router.interrupt(msg.responseId);
        if (msg.responseId && msg.playedText !== undefined && !session.committedResponses.has(msg.responseId)) {
          session.committedResponses.add(msg.responseId);
          session.conversation.recordTutorTurn({
            id: msg.responseId,
            playedText: msg.playedText,
            wasInterrupted: true,
          });
        }
        this.sendJson(session.ws, {
          type: 'interrupt_ack',
          responseId: msg.responseId,
          generationId: session.clientGenerationId,
          providerGenerationId: session.router.getStatus()?.generationId ?? 0,
        });
        break;
      }

      case 'playback_commit': {
        if (!session.committedResponses.has(msg.responseId)) {
          session.committedResponses.add(msg.responseId);
          session.conversation.recordTutorTurn({
            id: msg.responseId,
            playedText: msg.playedText,
            fullGeneratedText: msg.fullGeneratedText,
            wasInterrupted: msg.wasInterrupted,
          });
        }
        break;
      }

      case 'text_turn': {
        try {
          await session.router.sendTextTurn(msg.text);
        } catch (err) {
          this.sendJson(session.ws, {
            type: 'error',
            code: 'TEXT_TURN_FAILED',
            message: err instanceof Error ? err.message : 'Failed to process text turn.',
          });
        }
        break;
      }

      case 'reset_conversation': {
        session.clientGenerationId += 1;
        await session.router.interrupt('');
        session.conversation.reset();
        session.committedResponses.clear();
        await session.router.updateSettings(session.settings);
        this.sendJson(session.ws, {
          type: 'conversation_reset',
        });
        break;
      }

      case 'end_session': {
        await this.destroySession(session.id, 1000, 'Ended by client');
        break;
      }
    }
  }

  private handleRouterEvent(session: ActiveSession, event: RouterEvent): void {
    if (session.ws.readyState !== session.ws.OPEN) return;

    if (event.type === 'audio_chunk') {
      const frame = encodeServerAudioFrame({
        generationId: event.generationId,
        sampleRate: event.sampleRate,
        responseId: event.responseId,
        pcm: event.pcm,
      });
      session.ws.send(frame, { binary: true });
      return;
    }

    if (event.type === 'ready') {
      this.sendJson(session.ws, {
        type: 'provider_ready',
        provider: event.provider,
        model: event.model,
        resumed: event.resumed ?? false,
        quota: this.quota.getSnapshot(),
      });
      return;
    }

    if (event.type === 'metrics') {
      this.sendJson(session.ws, {
        ...event,
        quota: this.quota.getSnapshot(),
      });
      return;
    }

    if (event.type === 'provider_error') {
      this.sendJson(session.ws, {
        ...event,
        quota: this.quota.getSnapshot(),
      });
      return;
    }

    this.sendJson(session.ws, event);
  }

  private sendJson(ws: WebSocket, payload: unknown): void {
    if (ws.readyState !== ws.OPEN) return;
    ws.send(JSON.stringify(payload));
  }

  public async destroySession(
    sessionId: string,
    closeCode = 1000,
    closeReason = 'Session closed'
  ): Promise<void> {
    const session = this.sessions.get(sessionId);
    if (!session) return;

    this.sessions.delete(sessionId);
    clearTimeout(session.durationTimer);
    session.unsubscribe();

    try {
      await session.router.disconnect();
    } catch {
      // Ignore cleanup errors
    }

    if (
      session.ws.readyState === session.ws.OPEN ||
      session.ws.readyState === session.ws.CONNECTING
    ) {
      try {
        session.ws.close(closeCode, closeReason);
      } catch {
        // Ignore close errors
      }
    }
  }

  public async shutdownAll(): Promise<void> {
    const ids = Array.from(this.sessions.keys());
    await Promise.all(ids.map((id) => this.destroySession(id, 1001, 'Server shutting down')));
  }
}
