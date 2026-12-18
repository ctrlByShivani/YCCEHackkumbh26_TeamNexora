import { z } from 'zod';
import dotenv from 'dotenv';
import path from 'node:path';
import fs from 'node:fs';

// Load .env from repo root or backend directory if present
const candidateEnvPaths = [
  path.resolve(process.cwd(), '.env'),
  path.resolve(process.cwd(), '..', '.env'),
  path.resolve(import.meta.dirname, '..', '..', '..', '.env'),
];

for (const envPath of candidateEnvPaths) {
  if (fs.existsSync(envPath)) {
    dotenv.config({ path: envPath });
    break;
  }
}

const booleanStringSchema = z
  .string()
  .optional()
  .transform((v) => {
    if (v === undefined || v === '') return undefined;
    return v.toLowerCase() === 'true' || v === '1';
  });

const envSchema = z.object({
  PORT: z.coerce.number().int().min(1).max(65535).default(8000),
  NODE_ENV: z.enum(['development', 'production', 'test']).default('development'),

  GEMINI_API_KEY: z.string().trim().default(''),
  GEMINI_LIVE_MODEL: z.string().trim().default('gemini-live-1'),
  GEMINI_LIVE_VOICE: z.string().trim().default('Aoede'),

  GROQ_API_KEY: z.string().trim().default(''),
  GROQ_LLM_MODEL: z.string().trim().default('openai/gpt-oss-120b'),
  GROQ_FALLBACK_MODEL: z.string().trim().default('openai/gpt-oss-20b'),
  GROQ_STT_MODEL: z.string().trim().default('whisper-large-v3-turbo'),

  OLLAMA_BASE_URL: z.string().trim().url().default('http://127.0.0.1:11434'),
  OLLAMA_MODEL: z.string().trim().min(1).default('lfm3:1.7b'),

  PRIMARY_PROVIDER: z.enum(['gemini', 'groq', 'ollama']).default('ollama'),
  FALLBACK_PROVIDER: z.enum(['gemini', 'groq', 'ollama']).default('ollama'),
  ENABLE_AUTO_FALLBACK: booleanStringSchema.transform((v) => v ?? true),

  ENABLE_NOISE_CANCELLATION: booleanStringSchema.transform((v) => v ?? true),
  ENABLE_SPEAKER_VERIFICATION: booleanStringSchema.transform((v) => v ?? false),

  VAD_SPEECH_THRESHOLD: z.coerce.number().min(0.05).max(0.99).default(0.65),
  VAD_NEGATIVE_THRESHOLD: z.coerce.number().min(0.01).max(0.95).default(0.35),
  VAD_MIN_SPEECH_MS: z.coerce.number().int().min(20).max(2000).default(100),
  VAD_PRE_ROLL_MS: z.coerce.number().int().min(0).max(1000).default(300),
  VAD_ENDPOINT_MS: z.coerce.number().int().min(150).max(3000).default(500),

  MAX_SESSION_DURATION_MINUTES: z.coerce.number().int().min(1).max(180).default(30),
  MAX_CONCURRENT_SESSIONS: z.coerce.number().int().min(1).max(50).default(2),
  MAX_AUDIO_FRAME_BYTES: z.coerce.number().int().min(1024).max(1048576).default(65536),
  RATE_LIMIT_WINDOW_MS: z.coerce.number().int().min(1000).default(60000),
  RATE_LIMIT_MAX_REQUESTS: z.coerce.number().int().min(5).max(1000).default(60),

  ALLOWED_ORIGIN: z.string().trim().default('http://localhost:5173'),
});

export type AppConfig = z.infer<typeof envSchema>;

export function loadConfig(overrides: Record<string, string | undefined> = {}): AppConfig {
  const merged = { ...process.env, ...overrides };
  const parsed = envSchema.safeParse(merged);
  if (!parsed.success) {
    const details = parsed.error.issues
      .map((i) => `${i.path.join('.')}: ${i.message}`)
      .join('; ');
    throw new Error(`Invalid environment configuration: ${details}`);
  }
  return parsed.data;
}

export const config: AppConfig = loadConfig();

export function getAllowedOrigins(cfg: AppConfig = config): string[] {
  return cfg.ALLOWED_ORIGIN.split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}
