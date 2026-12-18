/**
 * Encodes raw mono 16-bit little-endian PCM buffers into an in-memory RIFF/WAV buffer.
 * Avoids temporary disk writes for Groq Whisper STT fallback.
 */
export function encodePcm16ToWav(
  pcmChunks: Buffer[],
  sampleRate = 16000,
  numChannels = 1
): Buffer {
  const pcmData = pcmChunks.length === 1 ? pcmChunks[0] : Buffer.concat(pcmChunks);
  const bitsPerSample = 16;
  const byteRate = (sampleRate * numChannels * bitsPerSample) / 8;
  const blockAlign = (numChannels * bitsPerSample) / 8;
  const header = Buffer.alloc(44);

  header.write('RIFF', 0, 'ascii');
  header.writeUInt32LE(36 + pcmData.byteLength, 4);
  header.write('WAVE', 8, 'ascii');
  header.write('fmt ', 12, 'ascii');
  header.writeUInt32LE(16, 16); // PCM subchunk size
  header.writeUInt16LE(1, 20); // PCM format = 1
  header.writeUInt16LE(numChannels, 22);
  header.writeUInt32LE(sampleRate, 24);
  header.writeUInt32LE(byteRate, 28);
  header.writeUInt16LE(blockAlign, 32);
  header.writeUInt16LE(bitsPerSample, 34);
  header.write('data', 36, 'ascii');
  header.writeUInt32LE(pcmData.byteLength, 40);

  return Buffer.concat([header, pcmData]);
}
