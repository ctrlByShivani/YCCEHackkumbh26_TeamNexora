import http from 'node:http';
import express from 'express';
import cors from 'cors';
import { WebSocketServer } from 'ws';
import { z } from 'zod';
import { config, getAllowedOrigins, type AppConfig } from './config/env.js';
import { createApiRateLimiter, verifyWebSocketOrigin } from './middleware/security.js';
import { QuotaManager } from './services/QuotaManager.js';
import { SessionManager } from './services/SessionManager.js';
import { evaluateMathExpression } from './tools/Calculator.js';
import { KnowledgeRetrievalService } from './tools/KnowledgeRetrieval.js';
import { TutorToolExecutor } from './tools/toolExecutor.js';

const KNOWN_PAID_OR_BLOCKED_MODELS = new Set([
  'gpt-4o',
  'gpt-4o-realtime-preview',
  'gpt-4-turbo',
  'elevenlabs',
]);

export interface AppServerHandle {
  server: http.Server;
  wss: WebSocketServer;
  quota: QuotaManager;
  knowledge: KnowledgeRetrievalService;
  sessionManager: SessionManager;
  close: () => Promise<void>;
}

export function validateModelConfiguration(cfg: AppConfig): string[] {
  const warnings: string[] = [];

  for (const [label, modelId] of [
    ['GEMINI_LIVE_MODEL', cfg.GEMINI_LIVE_MODEL],
    ['GROQ_LLM_MODEL', cfg.GROQ_LLM_MODEL],
    ['GROQ_FALLBACK_MODEL', cfg.GROQ_FALLBACK_MODEL],
    ['GROQ_STT_MODEL', cfg.GROQ_STT_MODEL],
    ['OLLAMA_MODEL', cfg.OLLAMA_MODEL],
  ] as const) {
    if (!modelId) {
      warnings.push(`${label} is empty.`);
    } else if (KNOWN_PAID_OR_BLOCKED_MODELS.has(modelId.toLowerCase())) {
      throw new Error(
        `Configuration blocked: ${label}="${modelId}" is not permitted under the zero-paid-API policy.`
      );
    }
  }

  if (!cfg.GEMINI_API_KEY) {
    warnings.push('GEMINI_API_KEY is not set; Gemini Live primary engine is unavailable until configured.');
  }
  if (!cfg.GROQ_API_KEY) {
    warnings.push('GROQ_API_KEY is not set; Groq fallback engine is unavailable until configured.');
  }

  return warnings;
}

export function createTutorAppServer(cfg: AppConfig = config): AppServerHandle {
  const warnings = validateModelConfiguration(cfg);

  const app = express();
  const allowedOrigins = getAllowedOrigins(cfg);

  app.use(
    cors({
      origin: (origin, callback) => {
        if (!origin && cfg.NODE_ENV !== 'production') {
          callback(null, true);
          return;
        }
        if (origin && (allowedOrigins.includes('*') || allowedOrigins.includes(origin))) {
          callback(null, true);
          return;
        }
        callback(new Error('Origin not allowed by CORS'));
      },
      methods: ['GET', 'POST'],
    })
  );

  app.use(express.json({ limit: '64kb' }));
  app.use('/api', createApiRateLimiter(cfg));

  const quota = new QuotaManager({
    geminiConfigured: Boolean(cfg.GEMINI_API_KEY),
    groqConfigured: Boolean(cfg.GROQ_API_KEY),
    ollamaConfigured: Boolean(cfg.OLLAMA_BASE_URL && cfg.OLLAMA_MODEL),
  });

  const knowledge = new KnowledgeRetrievalService();
  const tools = new TutorToolExecutor(knowledge);
  const sessionManager = new SessionManager(cfg, quota, tools);

  app.get('/health', (_req, res) => {
    res.json({
      status: 'ok',
      uptimeSeconds: Math.round(process.uptime()),
      activeSessions: sessionManager.getActiveCount(),
      maxConcurrentSessions: cfg.MAX_CONCURRENT_SESSIONS,
      models: {
        geminiLive: cfg.GEMINI_LIVE_MODEL,
        groqLlm: cfg.GROQ_LLM_MODEL,
        groqFallbackLlm: cfg.GROQ_FALLBACK_MODEL,
        groqStt: cfg.GROQ_STT_MODEL,
        ollama: cfg.OLLAMA_MODEL,
        ollamaBaseUrl: cfg.OLLAMA_BASE_URL,
      },
      routing: {
        primary: cfg.PRIMARY_PROVIDER,
        fallback: cfg.FALLBACK_PROVIDER,
        autoFallback: cfg.ENABLE_AUTO_FALLBACK,
      },
      providersConfigured: {
        gemini: Boolean(cfg.GEMINI_API_KEY),
        groq: Boolean(cfg.GROQ_API_KEY),
        ollama: Boolean(cfg.OLLAMA_BASE_URL && cfg.OLLAMA_MODEL),
      },
      knowledgeBaseDocuments: knowledge.getDocumentCount(),
      warnings,
      quota: quota.getSnapshot(),
    });
  });

  const calcSchema = z.object({
    expression: z.string().min(1).max(400),
    operation: z.enum(['evaluate', 'simplify', 'derivative']).optional(),
    derivativeVariable: z.string().max(16).optional(),
    variables: z.record(z.string(), z.number()).optional(),
  });

  app.post('/api/tools/calculate', (req, res) => {
    const parsed = calcSchema.safeParse(req.body);
    if (!parsed.success) {
      res.status(400).json({ ok: false, error: 'Invalid calculation payload.' });
      return;
    }
    const result = evaluateMathExpression(parsed.data.expression, parsed.data);
    res.json(result);
  });

  const retrieveSchema = z.object({
    query: z.string().min(1).max(300),
    subject: z.string().max(80).optional(),
    topK: z.number().int().min(1).max(6).optional(),
  });

  app.post('/api/tools/retrieve', async (req, res) => {
    const parsed = retrieveSchema.safeParse(req.body);
    if (!parsed.success) {
      res.status(400).json({ ok: false, error: 'Invalid retrieval payload.' });
      return;
    }
    const result = await knowledge.retrieve(parsed.data.query, {
      subject: parsed.data.subject,
      topK: parsed.data.topK,
    });
    res.json(result);
  });

  const server = http.createServer(app);
  const wss = new WebSocketServer({
    server,
    path: '/ws/tutor',
    maxPayload: cfg.MAX_AUDIO_FRAME_BYTES + 4096,
    verifyClient: (info, done) => {
      if (!verifyWebSocketOrigin(info.req, cfg)) {
        done(false, 403, 'Origin not allowed');
        return;
      }
      if (!sessionManager.canAcceptSession()) {
        done(false, 503, 'Maximum concurrent tutoring sessions reached');
        return;
      }
      done(true);
    },
  });

  wss.on('connection', (ws) => {
    const sessionId = sessionManager.createSession(ws);
    if (!sessionId) {
      ws.close(1013, 'Server busy: concurrent session limit reached');
      return;
    }

    ws.on('message', (data, isBinary) => {
      void sessionManager.handleIncomingMessage(
        sessionId,
        data as Buffer | ArrayBuffer | Buffer[],
        isBinary
      );
    });

    ws.on('close', () => {
      void sessionManager.destroySession(sessionId, 1000, 'Client disconnected');
    });

    ws.on('error', () => {
      void sessionManager.destroySession(sessionId, 1011, 'WebSocket error');
    });
  });

  return {
    server,
    wss,
    quota,
    knowledge,
    sessionManager,
    close: async () => {
      await sessionManager.shutdownAll();
      await new Promise<void>((resolve) => {
        wss.close(() => {
          server.close(() => resolve());
        });
      });
    },
  };
}

// Start server only when executed as entrypoint (not when imported in tests)
const isMainModule =
  process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/\\/g, '/').split('/').pop() ?? '');

if (isMainModule) {
  const handle = createTutorAppServer(config);
  const warnings = validateModelConfiguration(config);
  for (const w of warnings) {
    console.warn(`[Tutor AI][Config] ${w}`);
  }

  handle.server.on('error', (err: NodeJS.ErrnoException) => {
    if (err.code === 'EADDRINUSE') {
      console.error(
        `[Tutor AI] Port ${config.PORT} is already in use by another process. Free port ${config.PORT} or set a different PORT in .env.`
      );
      process.exit(1);
    }
    console.error('[Tutor AI] HTTP server error:', err.message);
    process.exit(1);
  });

  handle.server.listen(config.PORT, () => {
    console.log(`[Tutor AI] Backend listening on http://localhost:${config.PORT}`);
    console.log(`[Tutor AI] Health endpoint: http://localhost:${config.PORT}/health`);
    console.log(`[Tutor AI] WebSocket endpoint: ws://localhost:${config.PORT}/ws/tutor`);
  });

  const shutdown = () => {
    console.log('[Tutor AI] Shutting down gracefully...');
    void handle.close().then(() => process.exit(0));
  };

  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}
