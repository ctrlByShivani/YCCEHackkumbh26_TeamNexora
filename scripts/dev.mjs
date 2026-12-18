import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';

const rootDir = path.resolve(import.meta.dirname, '..');
const backendDir = path.join(rootDir, 'backend');
const frontendDir = path.join(rootDir, 'frontend');

// Read PORT from .env if present so Vite proxy automatically targets the configured backend port
let backendPort = process.env.PORT || '8000';
const dotEnvPath = path.join(rootDir, '.env');
if (fs.existsSync(dotEnvPath)) {
  const lines = fs.readFileSync(dotEnvPath, 'utf8').split(/\r?\n/);
  for (const line of lines) {
    const match = /^\s*PORT\s*=\s*(\d+)\s*$/.exec(line);
    if (match) {
      backendPort = match[1];
      break;
    }
  }
}

// Sync local VAD / ONNX WASM assets before starting Vite
execFileSync(process.execPath, [path.join(frontendDir, 'scripts', 'sync-assets.mjs')], {
  cwd: frontendDir,
  stdio: 'inherit',
});

const sharedEnv = {
  ...process.env,
  VITE_PROXY_TARGET: process.env.VITE_PROXY_TARGET || `http://localhost:${backendPort}`,
};

const procs = [];

function startNodeService(name, scriptPath, args, cwd) {
  // Keep stdin piped (not closed) so Vite/tsx do not auto-exit when launched non-interactively
  const child = spawn(process.execPath, [scriptPath, ...args], {
    cwd,
    stdio: ['pipe', 'inherit', 'inherit'],
    env: sharedEnv,
  });

  child.on('exit', (code, signal) => {
    if (code !== 0 && signal !== 'SIGTERM' && signal !== 'SIGINT') {
      console.error(`[${name}] exited with code ${code}`);
    }
  });

  procs.push(child);
  return child;
}

startNodeService(
  'backend',
  path.join(backendDir, 'node_modules', 'tsx', 'dist', 'cli.mjs'),
  ['watch', 'src/server.ts'],
  backendDir
);

startNodeService(
  'frontend',
  path.join(frontendDir, 'node_modules', 'vite', 'bin', 'vite.js'),
  ['--port', '5173', '--clearScreen', 'false'],
  frontendDir
);

function shutdown() {
  for (const child of procs) {
    if (!child.killed) {
      child.kill('SIGTERM');
    }
  }
  process.exit(0);
}

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
