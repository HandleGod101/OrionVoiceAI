/* Orb driver only. Reads state app.js already sets; writes nothing app.js owns.
   Delete this file (and its <script> tag) and the page works, minus the orb animation. */
(() => {
  const $ = (id) => document.getElementById(id);
  const pill = $("statusPill"), phase = $("callPhase"), audio = $("remoteAudio"), orb = $("orb");
  if (!pill || !phase || !orb) return;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  function deriveState() {
    const text = (phase.textContent || "").toLowerCase();
    const shown = !phase.classList.contains("hidden");
    let state = "idle";
    if (pill.classList.contains("live")) state = "live";
    else if (shown && /connecting/.test(text)) state = "connecting";
    else if (shown && /ring|incoming|dialing/.test(text)) state = "ringing";
    else if (pill.classList.contains("connecting")) state = "connecting";
    if (document.body.dataset.call !== state) {
      document.body.dataset.call = state;
      state === "live" ? startMeter() : stopMeter();
    }
  }
  const watch = new MutationObserver(deriveState);
  watch.observe(pill, { attributes: true, attributeFilter: ["class"] });
  watch.observe(phase, { attributes: true, childList: true, characterData: true, subtree: true });

  let ctx, analyser, source, bins, lastStream, raf = 0, level = 0;
  function attachStream() {
    const stream = audio.srcObject;
    if (!stream || stream === lastStream) return;
    try {
      ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
      if (!analyser) {
        analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.6;
        bins = new Uint8Array(analyser.frequencyBinCount);
      }
      source?.disconnect();
      source = ctx.createMediaStreamSource(stream);
      source.connect(analyser); // not routed to speakers: no double playback
      lastStream = stream;
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
    } catch (_) { /* orb falls back to its CSS glow */ }
  }
  function tick() {
    attachStream();
    if (analyser && !reduceMotion.matches) {
      analyser.getByteFrequencyData(bins);
      let sum = 0;
      for (let i = 0; i < 40; i++) sum += bins[i];
      level += (Math.min(1, sum / 40 / 90) - level) * 0.35;
      orb.style.setProperty("--level", level.toFixed(3));
    }
    raf = requestAnimationFrame(tick);
  }
  function startMeter() { if (!raf) raf = requestAnimationFrame(tick); }
  function stopMeter() { if (raf) cancelAnimationFrame(raf); raf = 0; level = 0; orb.style.setProperty("--level", 0); }

  deriveState();
})();
