import { rateLimit } from 'express-rate-limit';
import type { IncomingMessage } from 'node:http';
import type { AppConfig } from '../config/env.js';
import { getAllowedOrigins } from '../config/env.js';

export function createApiRateLimiter(cfg: AppConfig) {
  return rateLimit({
    windowMs: cfg.RATE_LIMIT_WINDOW_MS,
    max: cfg.RATE_LIMIT_MAX_REQUESTS,
    standardHeaders: true,
    legacyHeaders: false,
    message: {
      error: 'Too many requests. Please wait before retrying.',
    },
  });
}

export function isOriginAllowed(originHeader: string | undefined, cfg: AppConfig): boolean {
  const allowed = getAllowedOrigins(cfg);
  if (allowed.includes('*')) return true;

  // Non-browser local health checks or explicit localhost requests in dev without Origin header
  if (!originHeader) {
    return cfg.NODE_ENV !== 'production';
  }

  return allowed.includes(originHeader);
}

export function verifyWebSocketOrigin(req: IncomingMessage, cfg: AppConfig): boolean {
  const origin = req.headers.origin;
  return isOriginAllowed(origin, cfg);
}
