import fs from 'node:fs';
import path from 'node:path';

const frontendDir = path.resolve(import.meta.dirname, '..');
const publicVadDir = path.join(frontendDir, 'public', 'vad');
const publicKokoroOrtDir = path.join(frontendDir, 'public', 'kokoro-ort');

fs.mkdirSync(publicVadDir, { recursive: true });
fs.mkdirSync(publicKokoroOrtDir, { recursive: true });

function copyMatchingFiles(srcDir, predicate, destDir) {
  if (!fs.existsSync(srcDir)) return [];
  const copied = [];
  for (const entry of fs.readdirSync(srcDir)) {
    if (!predicate(entry)) continue;
    const src = path.join(srcDir, entry);
    const dest = path.join(destDir, entry);
    fs.copyFileSync(src, dest);
    copied.push(entry);
  }
  return copied;
}

const vadDist = [
  path.join(frontendDir, 'node_modules', '@ricky0123', 'vad-web', 'dist'),
  path.join(frontendDir, '..', 'node_modules', '@ricky0123', 'vad-web', 'dist'),
].find((p) => fs.existsSync(p));

const ortDist = [
  path.join(frontendDir, 'node_modules', 'onnxruntime-web', 'dist'),
  path.join(frontendDir, '..', 'node_modules', 'onnxruntime-web', 'dist'),
].find((p) => fs.existsSync(p));

const kokoroOrtDist = [
  path.join(frontendDir, 'node_modules', 'kokoro-js', 'node_modules', 'onnxruntime-web', 'dist'),
].find((p) => fs.existsSync(p)) ?? ortDist;

const isOrtRuntimeFile = (name) =>
  name.startsWith('ort-wasm') && (name.endsWith('.wasm') || name.endsWith('.mjs'));

const copiedVad = vadDist
  ? copyMatchingFiles(
      vadDist,
      (name) => name.endsWith('.onnx') || name.endsWith('.worklet.js') || name.endsWith('.worklet.bundle.min.js'),
      publicVadDir
    )
  : [];

const copiedOrt = ortDist ? copyMatchingFiles(ortDist, isOrtRuntimeFile, publicVadDir) : [];
const copiedKokoroOrt = kokoroOrtDist
  ? copyMatchingFiles(kokoroOrtDist, isOrtRuntimeFile, publicKokoroOrtDir)
  : [];

console.log(
  `[sync-assets] Copied ${copiedVad.length} VAD, ${copiedOrt.length} ORT (/vad/), and ${copiedKokoroOrt.length} Kokoro ORT (/kokoro-ort/) files`
);
