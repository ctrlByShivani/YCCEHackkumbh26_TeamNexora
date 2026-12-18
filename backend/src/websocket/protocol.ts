import { z } from 'zod';

export const BINARY_FRAME_CLIENT_AUDIO = 0x01;
export const BINARY_FRAME_SERVER_AUDIO = 0x02;

export const sessionSettingsSchema = z.object({
  language: z.enum(['auto', 'en', 'hi', 'mr', 'hinglish']).default('auto'),
  level: z.enum(['school', 'college', 'general']).default('general'),
  subject: z.string().trim().max(120).default(''),
  providerMode: z.enum(['auto', 'gemini-only', 'groq-only', 'ollama-only']).default('ollama-only'),
  voiceName: z.string().trim().max(64).optional(),
});

export const clientControlMessageSchema = z.discriminatedUnion('type', [
  z.object({
    type: z.literal('start_session'),
    settings: sessionSettingsSchema.optional(),
  }),
  z.object({
    type: z.literal('update_settings'),
    settings: sessionSettingsSchema.partial(),
  }),
  z.object({
    type: z.literal('audio_stream_end'),
    generationId: z.number().int().nonnegative().optional(),
  }),
  z.object({
    type: z.literal('interrupt'),
    responseId: z.string().max(128).default(''),
    reason: z.enum(['vad_barge_in', 'manual', 'voice_lock_reject']).default('vad_barge_in'),
    playedText: z.string().max(16000).optional(),
  }),
  z.object({
    type: z.literal('playback_commit'),
    responseId: z.string().max(128),
    playedText: z.string().max(16000),
    fullGeneratedText: z.string().max(16000).optional(),
    wasInterrupted: z.boolean().default(false),
  }),
  z.object({
    type: z.literal('text_turn'),
    text: z.string().trim().min(1).max(4000),
  }),
  z.object({
    type: z.literal('reset_conversation'),
  }),
  z.object({
    type: z.literal('end_session'),
  }),
  z.object({
    type: z.literal('ping'),
    clientTs: z.number().finite(),
  }),
]);

export type ClientControlMessage = z.infer<typeof clientControlMessageSchema>;

export function decodeClientAudioFrame(
  data: Buffer
): { generationId: number; pcm: Buffer } | null {
  if (data.byteLength < 6) return null;
  if (data.readUInt8(0) !== BINARY_FRAME_CLIENT_AUDIO) return null;
  const generationId = data.readUInt32LE(1);
  const pcm = data.subarray(5);
  return { generationId, pcm };
}

export function encodeServerAudioFrame(params: {
  generationId: number;
  sampleRate: number;
  responseId: string;
  pcm: Buffer;
}): Buffer {
  const idBuf = Buffer.from(params.responseId.slice(0, 64), 'utf8');
  const headerLen = 10 + idBuf.byteLength;
  const frame = Buffer.allocUnsafe(headerLen + params.pcm.byteLength);

  frame.writeUInt8(BINARY_FRAME_SERVER_AUDIO, 0);
  frame.writeUInt32LE(params.generationId >>> 0, 1);
  frame.writeUInt32LE(params.sampleRate >>> 0, 5);
  frame.writeUInt8(idBuf.byteLength, 9);
  idBuf.copy(frame, 10);
  params.pcm.copy(frame, headerLen);

  return frame;
}
