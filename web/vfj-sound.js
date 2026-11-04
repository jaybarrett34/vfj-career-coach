/* VFJ sound: everything is synthesized with the Web Audio API, so there are no files to download,
   nothing to license (royalty-free by construction) and every sound shares one clock and one key.
   - click()        soft wooden tick for buttons / links / toggles
   - swoosh(dir)    filtered-noise sweep for the carousel ('in' = lift card, 'out' = put it back)
   - chord(name)    low felt-piano voicings in D major, quantized to a 72 bpm grid so sequences move together
   Off switch persists in localStorage. Audio starts only after the first user gesture (browser policy). */
(function () {
  'use strict';
  const KEY = 'vfj.sound';
  let enabled = true;
  try { enabled = localStorage.getItem(KEY) !== 'off'; } catch (e) {}
  let ctx = null, out = null, verb = null, lastClick = 0;
  const BEAT = 60 / 72;                       // shared tempo: chords land on eighth-notes of this grid

  function ensure() {
    if (!enabled) return null;
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
      const comp = ctx.createDynamicsCompressor();
      comp.threshold.value = -18; comp.ratio.value = 3;
      out = ctx.createGain(); out.gain.value = 0.55;
      out.connect(comp); comp.connect(ctx.destination);
      // small room reverb from a generated impulse (no file)
      verb = ctx.createConvolver();
      const len = Math.floor(ctx.sampleRate * 2.4), ir = ctx.createBuffer(2, len, ctx.sampleRate);
      for (let ch = 0; ch < 2; ch++) { const d = ir.getChannelData(ch); for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3.2); }
      verb.buffer = ir;
      const wet = ctx.createGain(); wet.gain.value = 0.32;
      verb.connect(wet); wet.connect(out);
    }
    if (ctx.state === 'suspended') ctx.resume();
    return ctx;
  }

  const quantize = t => Math.ceil(t / (BEAT / 2)) * (BEAT / 2);
  const hz = midi => 440 * Math.pow(2, (midi - 69) / 12);

  function click(soft) {
    const c = ensure(); if (!c) return;
    const now = c.currentTime; if (now - lastClick < 0.03) return; lastClick = now;
    const o = c.createOscillator(), g = c.createGain();
    o.type = 'sine';
    o.frequency.setValueAtTime(soft ? 900 : 1500, now);
    o.frequency.exponentialRampToValueAtTime(soft ? 520 : 760, now + 0.05);
    g.gain.setValueAtTime(0.0001, now);
    g.gain.exponentialRampToValueAtTime(soft ? 0.05 : 0.07, now + 0.004);
    g.gain.exponentialRampToValueAtTime(0.0001, now + 0.07);
    o.connect(g); g.connect(out); o.start(now); o.stop(now + 0.08);
  }

  let noiseBuf = null;
  function noise(c) {
    if (!noiseBuf) { noiseBuf = c.createBuffer(1, c.sampleRate, c.sampleRate); const d = noiseBuf.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; }
    const s = c.createBufferSource(); s.buffer = noiseBuf; s.loop = true; return s;
  }

  function swoosh(dir) {
    const c = ensure(); if (!c) return;
    const now = c.currentTime, dur = 0.46, up = dir !== 'out';
    const src = noise(c), bp = c.createBiquadFilter(), g = c.createGain(), pan = c.createStereoPanner ? c.createStereoPanner() : null;
    bp.type = 'bandpass'; bp.Q.value = 0.9;
    bp.frequency.setValueAtTime(up ? 380 : 2600, now);
    bp.frequency.exponentialRampToValueAtTime(up ? 2600 : 380, now + dur);
    g.gain.setValueAtTime(0.0001, now);
    g.gain.exponentialRampToValueAtTime(0.16, now + dur * 0.45);
    g.gain.exponentialRampToValueAtTime(0.0001, now + dur);
    src.connect(bp); bp.connect(g);
    if (pan) { pan.pan.setValueAtTime(up ? -0.5 : 0.5, now); pan.pan.linearRampToValueAtTime(up ? 0.5 : -0.5, now + dur); g.connect(pan); pan.connect(out); pan.connect(verb); }
    else { g.connect(out); g.connect(verb); }
    src.start(now); src.stop(now + dur + 0.05);
  }

  // Felt-piano voice: a few harmonics, quick attack, long exponential decay, darkened by a low-pass.
  function note(c, midi, t, vel, len) {
    const f = hz(midi), lp = c.createBiquadFilter(), g = c.createGain();
    lp.type = 'lowpass'; lp.frequency.value = 1400 + vel * 1200; lp.Q.value = 0.4;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(vel * 0.11, t + 0.012);
    g.gain.exponentialRampToValueAtTime(vel * 0.05, t + 0.35);
    g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    [[1, 1], [2, 0.42], [3, 0.16], [4, 0.07]].forEach(([h, a], i) => {
      const o = c.createOscillator(), og = c.createGain();
      o.type = 'sine'; o.frequency.value = f * h * (1 + i * 0.0007);   // tiny stretch, like real strings
      og.gain.value = a; o.connect(og); og.connect(lp); o.start(t); o.stop(t + len + 0.05);
    });
    lp.connect(g); g.connect(out); g.connect(verb);
  }

  // Low voicings, all diatonic to D major so any sequence of them sounds intentional.
  const CHORDS = {
    start:     { notes: [38, 45, 54, 61, 64], roll: 0.07, vel: 0.85, len: 4.2 },   // Dmaj9   (interview begins)
    listening: { notes: [40, 47, 55, 62, 66], roll: 0.05, vel: 0.55, len: 3.0 },   // Em9     (your turn)
    thinking:  { notes: [35, 42, 50, 57, 61], roll: 0.06, vel: 0.5,  len: 3.2 },   // Bm9     (interviewer thinking)
    speaking:  { notes: [43, 50, 59, 66, 69], roll: 0.04, vel: 0.45, len: 2.6 },   // Gmaj9   (interviewer speaks)
    mode:      { notes: [50, 57, 62],         roll: 0.05, vel: 0.5,  len: 1.8 },   // D5 open (mode switch)
    warn:      { notes: [45, 52, 57, 62],     roll: 0.09, vel: 0.6,  len: 3.0 },   // Asus4   (one minute left)
    end:       { seq: [[[45, 52, 59, 62], 0], [[38, 45, 54, 57, 61], 2]], vel: 0.8, len: 4.6 }, // Asus → Dmaj7 cadence
  };

  function chord(name) {
    const c = ensure(); if (!c) return;
    const ch = CHORDS[name]; if (!ch) return;
    const t0 = quantize(c.currentTime + 0.02);
    if (ch.seq) { ch.seq.forEach(([notes, beats]) => notes.forEach((m, i) => note(c, m, t0 + beats * BEAT + i * 0.06, ch.vel, ch.len))); return; }
    ch.notes.forEach((m, i) => note(c, m, t0 + i * ch.roll, ch.vel * (1 - i * 0.06), ch.len));
  }

  function setEnabled(on) {
    enabled = !!on;
    try { if (localStorage.getItem('vfj.consent') === 'accepted') localStorage.setItem(KEY, on ? 'on' : 'off'); } catch (e) {}  // optional preference: only kept with consent
    if (!on && ctx) ctx.suspend(); else if (on) { ensure(); click(true); }
  }

  // One delegated listener: every button, link, toggle and select gets the soft click.
  document.addEventListener('pointerdown', e => {
    if (!enabled || e.button !== 0) return;
    const el = e.target.closest && e.target.closest('button, a, .seg-opt, select, label.radio, [role="button"]');
    if (el && !el.closest('[data-nosound]')) click(el.classList.contains('seg-opt'));
  }, true);

  function forgetPreference() { try { localStorage.removeItem(KEY); } catch (e) {} }
  window.VFJSound = { click, swoosh, chord, setEnabled, forgetPreference, get enabled() { return enabled; } };
})();
