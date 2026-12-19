// Anuvad ED-02 browser client: full-duplex WebSocket audio + telemetry HUD.
// Every latency shown is measured, never estimated: server event times are mapped onto this
// browser's clock with an NTP-style offset, and "audible" times come from the audio worklet's
// render clock mapped through AudioContext.getOutputTimestamp() (includes output latency).
// A browser speech-synthesis fallback (tutor_chunk.speak === true) is measured at utterance onstart.
(() => {
  const $ = (id) => document.getElementById(id);
  const UP = 8, DOWN = 8;
  let ws, ctx, node, stream, pingTimer;
  let offset = 0, bestRtt = Infinity;              // server_ms - client_ms
  const turns = new Map();                         // turn -> {metrics, studentEl, tutorEl, chunks, card}
  const ttfas = [], cutoffs = [];
  let lastSpeechEnd = null, pendingBarge = null, stalePlayed = 0, staleDropped = 0;
  let seq = 0, curTurn = null, counters = {falseIgnored: 0, bargeRejected: 0, preemptiveDropped: 0};
  const sessionLog = [];
  let active = false, userStopped = false, tutorState = 'idle', learnerSpeaking = false, studentCount = 0;

  const nowMs = () => performance.timeOrigin + performance.now();
  const toServer = (clientMs) => clientMs + offset;
  const fmt = (v) => (v == null || isNaN(v)) ? '—' : `${Math.round(v)} ms`;
  const num = (v) => (v == null || isNaN(v)) ? '—' : `${Math.round(v)}`;   // pair tiles: one shared "ms" unit
  const pct = (a, p) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.max(0, Math.ceil(s.length * p) - 1)]; };
  const status = (t, level) => { const el = $('status'); el.textContent = t; el.className = `status ${level || ''}`; };

  function ctxToClientMs(ctxTime) {
    const ts = ctx.getOutputTimestamp();
    if (!ts || !ts.performanceTime) return nowMs();
    return performance.timeOrigin + ts.performanceTime + (ctxTime - ts.contextTime) * 1000;
  }

  function turn(t) {
    if (!turns.has(t)) turns.set(t, {chunks: [], spoken: -1});
    return turns.get(t);
  }

  // Chat bubble: header (who + language badge), spoken text, not-yet-spoken text, meta line.
  function addMsg(cls, text, meta) {
    const empty = $('emptylog'); if (empty) empty.remove();
    const el = document.createElement('div');
    el.className = `msg ${cls}`;
    el.innerHTML = '<div class="who"><span class="name"></span><span class="badge" hidden></span></div>' +
      '<span class="spoken"></span><span class="pending"></span><span class="meta"></span>';
    el.querySelector('.name').textContent = cls === 'student' ? 'You' : 'Tutor';
    el.querySelector('.spoken').textContent = text || '';
    el.querySelector('.meta').textContent = meta || '';
    $('log').appendChild(el);
    $('log').scrollTop = $('log').scrollHeight;
    return el;
  }

  // ---------------------------------------------------------------- toast + connection chip
  let toastTimer;
  function toast(t, level) {
    const el = $('toast'); el.textContent = t; el.className = `toast ${level || ''}`; el.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, 6000);
  }
  function conn(state) {
    const el = $('chip_conn');
    el.className = `chip conn ${state === 'live' ? 'on' : state === 'connecting' ? 'wait' : ''}`;
    $('connstate').textContent = state;
  }

  // ---------------------------------------------------------------- session
  async function start() {
    if (active) return;
    $('start').disabled = true;
    userStopped = false;
    try {
      stream = await navigator.mediaDevices.getUserMedia({audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1}});
    } catch (e) {
      status(`Microphone permission is needed (${e && e.name ? e.name : 'unavailable'}).`, 'bad');
      toast('No microphone available. Allow microphone access in the browser and try again.', 'bad');
      $('start').disabled = false; return;
    }
    try {
      ctx = new AudioContext({sampleRate: 16000, latencyHint: 'interactive'});
      await ctx.audioWorklet.addModule('/static/duplex-worklet.js');
      node = new AudioWorkletNode(ctx, 'duplex', {numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1]});
      ctx.createMediaStreamSource(stream).connect(node);
      node.connect(ctx.destination);
      node.port.onmessage = (e) => onWorklet(e.data);
      $('outlat').textContent = `output ${Math.round(((ctx.outputLatency || 0) + ctx.baseLatency) * 1000)} ms · ${ctx.sampleRate} Hz`;
    } catch (e) {
      status(`Audio engine failed to start: ${e && e.message ? e.message : e}`, 'bad');
      stop(); return;
    }

    const sock = ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
    ws.binaryType = 'arraybuffer';
    // Callbacks from an older socket (e.g. after a quick End → Start) must not touch the new session.
    ws.onopen = () => {
      if (sock !== ws) return;
      const terms = $('terms').value.split(',').map((s) => s.trim()).filter(Boolean);
      const hello = {type: 'hello', language: $('lang').value, client: 'browser'};
      if (terms.length) hello.keyterms = terms;
      ws.send(JSON.stringify(hello));
      ping(); pingTimer = setInterval(ping, 2000);
    };
    ws.onmessage = (e) => {
      if (sock !== ws) return;
      if (typeof e.data !== 'string') return onAudio(e.data);
      let ev; try { ev = JSON.parse(e.data); } catch (_) { return; }
      try { onEvent(ev); } catch (err) { console.error('event', ev && ev.type, err); }
    };
    ws.onerror = () => { if (sock === ws && !userStopped) status('Connection error: is the engine running?', 'bad'); };
    ws.onclose = () => { if (sock !== ws) return; if (!userStopped) status('Disconnected.', 'warn'); stop(); };
    active = true;
    $('stop').disabled = false; $('lang').disabled = true;
    conn('connecting');
    status('Connecting…');
    renderOrb();
  }

  function stop() {
    clearInterval(pingTimer);
    if (ws && ws.readyState <= 1) ws.close();
    if (stream) stream.getTracks().forEach((t) => t.stop());
    if (ctx) ctx.close().catch(() => {});
    ws = ctx = stream = node = null;
    bttsReset();
    active = false; learnerSpeaking = false;
    $('start').disabled = false; $('stop').disabled = true; $('lang').disabled = false;
    conn('offline');
    setTutor('idle');
    if (userStopped) status('Session ended. Press Start (or Space) to talk again.');
  }

  function ping() { if (ws && ws.readyState === 1) ws.send(JSON.stringify({type: 'ping', c: nowMs()})); }
  function send(obj) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); }

  // ---------------------------------------------------------------- audio
  function onAudio(buf) {
    if (!node) return;
    const dv = new DataView(buf);
    const t = dv.getUint32(0, true), chunk = dv.getUint16(4, true);
    const pcm = new Int16Array(buf.slice(DOWN));
    node.port.postMessage({type: 'audio', turn: t, chunk, pcm}, [pcm.buffer]);
  }

  // First audible sample of a turn (worklet or browser TTS): TTFA = audible - speech_end, server clock.
  function onAudibleStart(t, audible) {
    const tr = turn(t);
    const end = tr.metrics && tr.metrics.t_speech_end ? tr.metrics.t_speech_end : lastSpeechEnd;
    const ttfa = end ? audible - end : null;
    tr.ttfa = ttfa;
    if (ttfa != null) { ttfas.push(ttfa); renderTTFA(tr); }
    send({type: 'playback', event: 'start', turn: t, t_audible_server: audible, ttfa_ms: ttfa});
    setTutor('speaking');
    sessionLog.push({kind: 'ttfa', turn: t, ttfa_ms: ttfa, metrics: tr.metrics});
  }
  // A new sentence became audible: advance the spoken highlight and the companion card.
  function onChunkAudible(t, chunk) {
    const tr = turn(t);
    tr.spoken = Math.max(tr.spoken, chunk);
    renderTutor(t); syncCard(t);
  }

  function onWorklet(m) {
    if (m.type === 'mic') {
      if (!ws || ws.readyState !== 1) return;
      const out = new ArrayBuffer(UP + m.pcm.byteLength);
      const dv = new DataView(out);
      dv.setUint32(0, ++seq, true); dv.setFloat32(4, m.ref, true);
      new Int16Array(out, UP).set(m.pcm);
      ws.send(out);
    } else if (m.type === 'start') {
      if (!ctx) return;
      onAudibleStart(m.turn, toServer(ctxToClientMs(m.ctxTime)));
    } else if (m.type === 'chunk') {
      onChunkAudible(m.turn, m.chunk);
    } else if (m.type === 'drained') {
      send({type: 'playback', event: 'drained', turn: m.turn});
      stalePlayed = m.stalePlayed; renderStale();
      if (!bttsBusy()) setTutor('idle');
    } else if (m.type === 'paused') {
      if (!ctx) return;
      let silent = toServer(ctxToClientMs(m.ctxTime)), playing = m.wasPlaying;
      // Worklet was silent but browser TTS was talking: use the TTS pause instant instead.
      if (!playing && pendingBarge && pendingBarge.tts) { silent = pendingBarge.tts.silent; playing = true; }
      if (pendingBarge) {
        const cut = playing ? silent - pendingBarge.t_start : null;
        pendingBarge.cutoff = cut;
        if (cut != null) { cutoffs.push(cut); renderCut(cut); }
        else { $('cut').textContent = 'nothing playing'; $('cut').className = 'note'; }
        send({type: 'playback', event: 'paused', turn: m.turn, cutoff_ms: cut, t_silent_server: silent});
        sessionLog.push({kind: 'barge', turn: m.turn, cutoff_ms: cut});
      }
      setTutor('paused');
    } else if (m.type === 'cut_done') {
      staleDropped = m.staleDropped; renderStale();
      send({type: 'playback', event: 'cut_done', turn: m.turn, dropped: m.dropped});
    } else if (m.type === 'stale') {
      staleDropped = m.dropped; renderStale();
    }
  }

  // ---------------------------------------------------------------- browser TTS fallback
  // Isolated path used only when the server marks a chunk with speak:true (it could not synthesise).
  const synth = window.speechSynthesis || null;
  const btts = {q: [], cur: null, gen: 0, started: new Set(), idle: new Set(), warned: false};
  const bttsBusy = () => !!(btts.cur || btts.q.length);

  function bttsEnqueue(e) {
    if (!synth || typeof SpeechSynthesisUtterance === 'undefined') {
      if (!btts.warned) { btts.warned = true; status('⚠ Server audio unavailable and this browser has no speech synthesis. Use Chrome or Edge.', 'bad'); }
      return;
    }
    turn(e.turn).btts = true;
    btts.idle.delete(e.turn);
    btts.q.push({turn: e.turn, idx: e.idx, text: e.text, lang: e.lang || $('lang').value});
    if (!btts.cur) bttsNext();
  }

  function bttsNext() {
    const item = btts.q.shift();
    if (!item) { btts.cur = null; return; }
    btts.cur = item;
    const g = btts.gen;
    const u = new SpeechSynthesisUtterance(item.text);
    u.lang = item.lang;
    const base = String(item.lang).slice(0, 2).toLowerCase();   // prefer an installed voice for the language
    const v = synth.getVoices().find((x) => x.lang === item.lang) || synth.getVoices().find((x) => (x.lang || '').toLowerCase().startsWith(base));
    if (v) u.voice = v;
    let begun = false;
    u.onstart = () => {
      if (g !== btts.gen) return;
      begun = true;
      if (!btts.started.has(item.turn)) { btts.started.add(item.turn); onAudibleStart(item.turn, toServer(nowMs())); }
      onChunkAudible(item.turn, item.idx);
    };
    u.onerror = (ev) => {
      if (g !== btts.gen) return;
      const err = ev && ev.error;
      if (err && err !== 'interrupted' && err !== 'canceled') status(`⚠ Browser voice failed (${err}). Click the page once, or use Chrome/Edge with a ${item.lang} voice.`, 'warn');
      sessionLog.push({kind: 'btts_error', turn: item.turn, error: err});
      u.onend(ev);
    };
    let done = false;                         // onerror and onend may both fire: advance once
    u.onend = () => {
      if (g !== btts.gen || done) return;      // cancelled by a barge-in cut: ignore late callbacks
      done = true;
      // Never fabricate a timing: an utterance that ended without starting is reported, not measured.
      if (!begun && !btts.silentWarned) { btts.silentWarned = true; status('⚠ Browser voice produced no audio (no speech engine/voice installed?). Text is still shown.', 'warn'); }
      btts.cur = null;
      if (!btts.q.some((x) => x.turn === item.turn)) { btts.idle.add(item.turn); bttsMaybeDrained(item.turn); }
      bttsNext();
    };
    synth.speak(u);
  }

  // "drained" only once the server has sent the whole answer (tutor event) and nothing is queued.
  function bttsMaybeDrained(t) {
    const tr = turn(t);
    if (!btts.idle.has(t) || tr.final == null || tr.bttsDrained) return;
    if (btts.cur && btts.cur.turn === t) return;
    tr.bttsDrained = true;
    send({type: 'playback', event: 'drained', turn: t});
    if (!bttsBusy()) setTutor('idle');
  }

  function bttsReset() {
    btts.gen++; btts.q = []; btts.cur = null;
    if (synth) { try { synth.cancel(); synth.resume(); } catch (_) { /* ignore */ } }
  }

  // ---------------------------------------------------------------- server events
  function onEvent(e) {
    switch (e.type) {
      case 'pong': {
        const now = nowMs(), rtt = now - e.c;
        if (rtt < bestRtt * 1.5 || rtt < 5) { bestRtt = Math.min(bestRtt, rtt); offset = e.t_server - (e.c + now) / 2; }
        $('clock').textContent = `clock offset ${offset.toFixed(1)} ms · rtt ${rtt.toFixed(1)} ms`;
        break;
      }
      case 'ready': {
        const p = e.providers || {stt: e.stt, llm: e.llm, tts: e.tts};
        ['stt', 'llm', 'tts'].forEach((k) => setProvider(k, p[k], false));
        if (e.gpu != null) { $('chip_gpu').hidden = false; $('chip_gpu').classList.toggle('on', !!e.gpu); $('prov_gpu').textContent = e.gpu ? 'on' : 'off'; }
        const kt = Array.isArray(e.keyterms) ? e.keyterms : [];
        status(`Listening · STT ${p.stt || '—'} · LLM ${p.llm || '—'} · TTS ${p.tts || '—'} · ${kt.length} keyterms`);
        ktStatus(`${kt.length} active`);
        if (!$('terms').value) $('terms').value = kt.join(', ');
        conn('live'); renderOrb();
        break;
      }
      case 'provider': {
        const k = String(e.component || '').toLowerCase();
        if (!['stt', 'llm', 'tts'].includes(k)) break;
        setProvider(k, e.name, true);
        const msg = `${k.toUpperCase()} switched to ${e.name || 'fallback'}${e.reason ? ` · ${e.reason}` : ''}`;
        status(`⚠ ${msg}`, 'warn'); toast(msg);
        sessionLog.push({kind: 'provider', component: k, name: e.name, reason: e.reason, t: e.t_server});
        break;
      }
      case 'vad_level': {
        const prob = Math.max(0, Math.min(1, +e.prob || 0));
        $('prob').style.width = `${Math.round(prob * 100)}%`;
        $('level').textContent = `level ${e.rms_db} dB`;
        $('floor').textContent = `background ${e.noise_floor_db} dB`;
        $('echo').textContent = e.echo_gain == null ? 'echo —' : `echo gain ${e.echo_gain}`;
        $('vadinfo').textContent = `gated: noise ${e.gated_noise ?? 0} · echo ${e.gated_echo ?? 0}`;
        $('orb').style.setProperty('--s', (1 + prob * 0.32).toFixed(3));
        pushVad(prob);
        break;
      }
      case 'vad': {
        const st = {speech_start: 'speech', resume: 'speech', soft_end: 'soft', speech_end: 'idle'}[e.state] || 'idle';
        $('vadstate').className = `pill ${st}`;
        $('vadstate').textContent = e.state === 'speech_end' ? (e.rejected ? 'speech_end (rejected)' : 'speech_end') : e.state;
        if (e.state === 'speech_end' && !e.rejected) lastSpeechEnd = e.t;
        vadState = st; learnerSpeaking = st === 'speech' || st === 'soft';
        $('partialbox').classList.toggle('active', learnerSpeaking);
        sessionLog.push({kind: 'vad', state: e.state, t: e.t});
        renderOrb();
        break;
      }
      case 'partial':
        $('partial').textContent = e.text || '—'; $('partialtag').textContent = 'live';
        $('partialbox').classList.add('active');
        break;
      case 'final_segment':
        $('partial').textContent = e.text || '—'; $('partialtag').textContent = 'segment';
        break;
      case 'final': {
        const tr = turn(e.turn);
        $('partial').textContent = '—'; $('partialtag').textContent = 'live';
        $('partialbox').classList.remove('active');
        // An early (pre-speech_end) final for the same utterance is replaced, not duplicated.
        const prev = [...turns.values()].find((x) => x.utt === e.utt && x.studentEl);
        tr.utt = e.utt;
        if (prev) tr.studentEl = prev.studentEl; else { tr.studentEl = addMsg('student', ''); studentCount++; }
        tr.studentEl.querySelector('.spoken').textContent = e.text;
        const mix = Math.round((e.code_mix || 0) * 100);
        tr.studentEl.querySelector('.meta').textContent =
          `code-mix ${mix}% English${e.corrections && e.corrections.length ? ' · term fix' : ''}`;
        const badge = tr.studentEl.querySelector('.badge'); badge.hidden = !e.lang; badge.textContent = e.lang || '';
        $('alang').textContent = e.lang || '—'; $('mix').textContent = `code-mix ${mix}% English`;
        $('turncount').textContent = `${studentCount} question${studentCount === 1 ? '' : 's'}`;
        setTutor('thinking');
        break;
      }
      case 'tutor_chunk': {
        const tr = turn(e.turn);
        tr.chunks[e.idx] = e.text;
        if (!tr.tutorEl) tr.tutorEl = addMsg('tutor', '', '');
        renderTutor(e.turn);
        if (e.speak === true) bttsEnqueue(e);
        break;
      }
      case 'tutor': {
        const tr = turn(e.turn);
        tr.final = e.text;
        if (tr.tutorEl) tr.tutorEl.querySelector('.meta').textContent =
          tr.btts ? 'browser voice (fallback)' : `${((e.audio_ms || 0) / 1000).toFixed(1)} s spoken`;
        if (tr.btts) bttsMaybeDrained(e.turn);
        break;
      }
      case 'card':
        turn(e.turn).card = e; curTurn = e.turn; renderCard(e); break;
      case 'turn_metrics':
        turn(e.turn).metrics = e; renderBreakdown(e); break;
      case 'barge':
        if (e.phase === 'pause') {
          pendingBarge = {t_start: e.t_start, turn: e.turn};
          if (bttsBusy() && synth) {               // browser TTS path: pause now, report via worklet notice
            synth.pause(); pendingBarge.tts = {silent: toServer(nowMs())};
          }
          if (node) node.port.postMessage({type: 'pause', turn: e.turn});
        } else if (e.phase === 'cut') {
          if (node) node.port.postMessage({type: 'cut', fence: e.fence, turn: e.turn});
          if (bttsBusy() || (synth && synth.paused)) bttsReset();
          const tr = turn(e.turn);
          if (tr.tutorEl) { tr.tutorEl.classList.add('cut'); tr.tutorEl.querySelector('.meta').textContent = `interrupted · ${e.reason || 'barge-in'}`; tr.cut = true; renderTutor(e.turn); }
          setTutor('idle');
        } else if (e.phase === 'resume') {
          if (node) node.port.postMessage({type: 'resume'});
          if (synth && synth.paused) synth.resume();
          counters.bargeRejected++; setTutor('speaking');
          if (pendingBarge) { $('cut').textContent = `${fmt(pendingBarge.cutoff)} (resumed: not speech)`; $('cut').className = 'note'; }
        }
        renderCounters();
        break;
      case 'ignored': counters.falseIgnored++; renderCounters(); setTutor('idle'); break;
      case 'keyterms':
        ktStatus(`${(e.terms || []).length} sent, awaiting provider ack…`, 'sent'); break;
      case 'keyterms_ack':
        ktStatus(`✓ provider applied (${e.count ?? '?'} terms)`, 'ok'); break;
      case 'error': case 'stt_error':
        status(`⚠ ${e.message || e.type}`, 'bad'); break;
      case 'stt_reconnected':
        status('STT reconnected.'); break;
    }
  }

  // ---------------------------------------------------------------- rendering
  const ORB_LABEL = {idle: 'Idle', ready: 'Your turn', listening: 'Listening', thinking: 'Thinking', speaking: 'Speaking', paused: 'Paused · barge-in'};
  const ORB_HINT = {idle: 'Press Start or the Space bar', ready: 'Ask a STEM question in any language',
    listening: 'Hearing you…', thinking: 'Composing an answer', speaking: 'Interrupt any time: just talk', paused: 'Checking whether you are speaking…'};
  function renderOrb() {
    const s = !active ? 'idle' : tutorState === 'paused' ? 'paused' : learnerSpeaking ? 'listening'
      : tutorState === 'speaking' ? 'speaking' : tutorState === 'thinking' ? 'thinking' : 'ready';
    const orb = $('orb');
    if (!orb.classList.contains(s)) { orb.className = `orb ${s}`; }
    if (!active) orb.style.setProperty('--s', '1');
    $('orbstate').className = `orbstate ${s}`; $('orbstate').textContent = ORB_LABEL[s];
    $('orbhint').textContent = ORB_HINT[s];
  }

  function setTutor(s) { tutorState = s; const el = $('tstate'); el.className = `pill ${s}`; el.textContent = s; renderOrb(); }

  function setProvider(k, name, fallback) {
    const chip = $(`chip_${k}`); if (!chip) return;
    $(`prov_${k}`).textContent = name || '—';
    chip.classList.toggle('fallback', !!fallback);
    chip.title = `${k.toUpperCase()}: ${name || 'unknown'}${fallback ? ' (fallback)' : ''}`;
  }

  function ktStatus(t, cls) { const el = $('ktstatus'); el.textContent = t; el.className = `ktstatus ${cls || ''}`; }

  function renderTutor(t) {
    const tr = turn(t);
    if (!tr.tutorEl) return;
    const spoken = tr.chunks.slice(0, tr.spoken + 1).join(' ');
    const pending = tr.cut ? '' : tr.chunks.slice(tr.spoken + 1).join(' ');
    tr.tutorEl.querySelector('.spoken').textContent = spoken;
    tr.tutorEl.querySelector('.pending').textContent = pending ? (spoken ? ' ' : '') + pending : '';
    $('log').scrollTop = $('log').scrollHeight;
  }

  function renderCard(c) {
    const el = $('card');
    el.className = `card ${c.kind || ''}`;
    $('cardkind').textContent = c.kind || '';
    el.innerHTML = '';
    const title = document.createElement('div'); title.className = 'title'; title.textContent = c.title || ''; el.appendChild(title);
    (c.lines || []).forEach((l, i) => { const d = document.createElement('div'); d.className = 'line'; d.dataset.i = i; d.textContent = l; el.appendChild(d); });
    if (c.checks && c.checks.length) { const k = document.createElement('div'); k.className = 'checks'; k.textContent = '✓ ' + c.checks.join(' · '); el.appendChild(k); }
    syncCard(c.turn);
  }

  const toks = (s) => new Set((s || '').toLowerCase().normalize('NFC').split(/[^\p{L}\p{N}]+/u).filter((w) => w.length > 1));
  function syncCard(t) {
    // Highlight the board line that best matches the sentence being spoken right now,
    // never moving backwards; falls back to sentence order.
    const tr = turn(t);
    if (!tr.card || tr.spoken < 0) return;
    const lines = [...$('card').querySelectorAll('.line')];
    if (!lines.length) return;
    const said = toks(tr.chunks[tr.spoken]);
    let best = -1, score = 0;
    lines.forEach((l, i) => { let s = 0; toks(l.textContent).forEach((w) => { if (said.has(w)) s++; }); if (s > score) { score = s; best = i; } });
    let idx = best >= 0 ? best : Math.min(tr.spoken, lines.length - 1);
    idx = Math.max(idx, tr.cardIdx || 0); tr.cardIdx = idx;
    lines.forEach((l, i) => l.classList.toggle('on', i === idx));
    const on = lines[idx]; if (on && on.scrollIntoView) on.scrollIntoView({block: 'nearest'});
  }

  function cls(v, good, ok) { return v == null ? '' : v < good ? 'ok' : v < ok ? 'warn' : 'bad'; }
  // Colour a HUD tile (left bar + border) and briefly flash it on update.
  function paint(tileId, c) {
    const t = $(tileId); if (!t) return;
    t.classList.remove('ok', 'warn', 'bad', 'flash'); if (c) t.classList.add(c);
    void t.offsetWidth; t.classList.add('flash');
  }
  function renderTTFA(tr) {
    $('ttfa').textContent = fmt(tr.ttfa); $('ttfa').className = cls(tr.ttfa, 900, 1500); paint('t_ttfa', cls(tr.ttfa, 900, 1500));
    const p50 = pct(ttfas, .5), p95 = pct(ttfas, .95);
    $('ttfa50').textContent = num(p50); $('ttfa50').className = cls(p50, 900, 1500);
    $('ttfa95').textContent = num(p95); $('ttfa95').className = cls(p95, 1500, 2000);
    $('ttfan').textContent = `n=${ttfas.length}`;
    const worst = [cls(p50, 900, 1500), cls(p95, 1500, 2000)];
    paint('t_ttfa50', worst.includes('bad') ? 'bad' : worst.includes('warn') ? 'warn' : 'ok');
    if (tr.metrics && tr.metrics.server_ttfa_ms != null) $('b_net').textContent = fmt(tr.ttfa - tr.metrics.server_ttfa_ms);
    drawSpark();
  }
  function renderCut(v) {
    $('cut').textContent = fmt(v); $('cut').className = cls(v, 300, 300); paint('t_cut', cls(v, 300, 300));
    const p50 = pct(cutoffs, .5), mx = Math.max(...cutoffs);
    $('cut50').innerHTML = `<span class="${cls(p50, 300, 300)}"></span><span class="sep">/</span><span class="${cls(mx, 300, 300)}"></span><span class="unit">ms</span>`;
    $('cut50').children[0].textContent = num(p50); $('cut50').children[2].textContent = num(mx);
    paint('t_cut50', cls(p50, 300, 300));
    $('cutn').textContent = `n=${cutoffs.length}`;
  }
  function renderStale() {
    $('stale').textContent = stalePlayed; $('stale').className = stalePlayed ? 'bad' : 'ok';
    $('t_stale').classList.remove('ok', 'bad'); $('t_stale').classList.add(stalePlayed ? 'bad' : 'ok');
    $('staledrop').textContent = `${staleDropped} stale packet${staleDropped === 1 ? '' : 's'} dropped by fence`;
  }
  function renderBreakdown(m) {
    $('b_stt').textContent = m.stt_final_after_speech_end_ms == null ? '—' : `${Math.round(m.stt_final_after_speech_end_ms)} ms`;
    $('b_llm').textContent = fmt(m.llm_first_token_ms);
    $('b_tts').textContent = fmt(m.tts_first_audio_after_text_ms);
    $('b_srv').textContent = fmt(m.server_ttfa_ms);
    $('b_pre').textContent = `${m.preemptive ? 'early gen' : 'after final'} / ${m.hedged ? 'hedged' : 'single'}`;
  }
  function renderCounters() {
    $('counters').textContent = `ignored (empty/filler): ${counters.falseIgnored} · barge resumed (not speech): ${counters.bargeRejected}`;
  }

  // Size a canvas to its CSS box at device pixel ratio; returns a 2D context in CSS pixels.
  function fitCanvas(c) {
    const r = c.getBoundingClientRect(), d = window.devicePixelRatio || 1;
    const w = Math.max(1, Math.round(r.width * d)), h = Math.max(1, Math.round(r.height * d));
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    const g = c.getContext('2d'); g.setTransform(d, 0, 0, d, 0, 0);
    return {g, w: r.width, h: r.height};
  }
  function drawSpark() {
    const {g, w, h} = fitCanvas($('spark'));
    g.clearRect(0, 0, w, h);
    const data = ttfas.slice(-40), max = Math.max(1600, ...data);
    const y = (v) => h - 5 - (v / max) * (h - 10);
    const x = (i) => data.length < 2 ? w / 2 : (i / (data.length - 1)) * (w - 12) + 6;
    // green zone below the 900 ms target, amber dashed target line, faint 1500 ms p95 line
    g.fillStyle = 'rgba(47,208,138,.07)'; g.fillRect(0, y(900), w, h - y(900));
    g.lineWidth = 1; g.setLineDash([2, 4]); g.strokeStyle = 'rgba(255,93,93,.35)';
    g.beginPath(); g.moveTo(0, y(1500)); g.lineTo(w, y(1500)); g.stroke();
    g.setLineDash([5, 4]); g.strokeStyle = '#f3b33d'; g.lineWidth = 1.5;
    g.beginPath(); g.moveTo(0, y(900)); g.lineTo(w, y(900)); g.stroke();
    g.setLineDash([]);
    if (!data.length) {
      g.fillStyle = '#5d677a'; g.font = '11px Segoe UI, sans-serif'; g.fillText('no turns yet', 8, 14); return;
    }
    const grad = g.createLinearGradient(0, 0, 0, h); grad.addColorStop(0, 'rgba(91,157,255,.35)'); grad.addColorStop(1, 'rgba(91,157,255,0)');
    g.beginPath(); data.forEach((v, i) => (i ? g.lineTo(x(i), y(v)) : g.moveTo(x(i), y(v))));
    if (data.length > 1) { g.lineTo(x(data.length - 1), h); g.lineTo(x(0), h); g.closePath(); g.fillStyle = grad; g.fill(); }
    g.beginPath(); data.forEach((v, i) => (i ? g.lineTo(x(i), y(v)) : g.moveTo(x(i), y(v))));
    g.strokeStyle = '#5b9dff'; g.lineWidth = 2; g.stroke();
    data.forEach((v, i) => {
      g.beginPath(); g.arc(x(i), y(v), 3, 0, Math.PI * 2);
      g.fillStyle = v < 900 ? '#2fd08a' : v < 1500 ? '#f3b33d' : '#ff5d5d'; g.fill();
    });
  }

  // VAD timeline: last ~N vad_level samples as bars (height = probability, colour = VAD state).
  const VADN = 160, vadHist = []; let vadState = 'idle', vadQueued = false;
  function pushVad(p) {
    vadHist.push({p, st: vadState}); if (vadHist.length > VADN) vadHist.shift();
    if (!vadQueued) { vadQueued = true; requestAnimationFrame(drawVad); }
  }
  function drawVad() {
    vadQueued = false;
    const {g, w, h} = fitCanvas($('vadline'));
    g.clearRect(0, 0, w, h);
    const bw = w / VADN;
    vadHist.forEach((s, i) => {
      const x = w - (vadHist.length - i) * bw, bh = Math.max(1, s.p * (h - 2));
      g.fillStyle = s.st === 'speech' ? '#2fd08a' : s.st === 'soft' ? '#f3b33d' : 'rgba(141,152,171,.45)';
      g.fillRect(x, h - bh, Math.max(1, bw - .5), bh);
    });
  }

  // ---------------------------------------------------------------- controls
  $('start').onclick = start;
  $('stop').onclick = () => { userStopped = true; stop(); };
  document.querySelectorAll('.presets button').forEach((b) => {
    b.onclick = () => {
      $('terms').value = b.dataset.p;
      document.querySelectorAll('.presets button').forEach((x) => x.classList.toggle('on', x === b));
    };
  });
  $('inject').onclick = () => {
    const terms = $('terms').value.split(',').map((s) => s.trim()).filter(Boolean).slice(0, 50);
    if (!ws) { ktStatus(`${terms.length} will be used at start`); return; }
    send({type: 'keyterms', terms});
  };
  $('export').onclick = () => {
    const blob = new Blob([JSON.stringify({ttfa_ms: ttfas, cutoff_ms: cutoffs, stale_played: stalePlayed,
      stale_dropped: staleDropped, events: sessionLog, exported: new Date().toISOString()}, null, 1)], {type: 'application/json'});
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `anuvad-ed02-session-${Date.now()}.json`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };
  // Space toggles start/end unless typing in a field or a button has focus (it would click twice).
  document.addEventListener('keydown', (e) => {
    if (e.code !== 'Space' || e.repeat || e.ctrlKey || e.altKey || e.metaKey) return;
    const t = e.target, tag = t && t.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || tag === 'BUTTON' || (t && t.isContentEditable)) return;
    e.preventDefault();
    if (active) { userStopped = true; stop(); } else if (!$('start').disabled) start();
  });
  window.addEventListener('resize', () => { drawSpark(); drawVad(); });

  renderOrb(); renderStale(); renderCounters(); drawSpark(); drawVad();
  if (!synth) status('Ready. Note: this browser has no speech synthesis, so the voice fallback is unavailable.', 'warn');
  else status('Ready. Press Start talking (or Space) and allow the microphone.');
})();
