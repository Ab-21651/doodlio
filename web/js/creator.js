(() => {
  const $ = (s) => document.querySelector(s);
  const API = 'api/v2';
  const MAX_BYTES = 8 * 1024 * 1024;
  const TYPES = ['image/png', 'image/jpeg', 'image/webp'];
  const STEPS = ['choose', 'frame', 'skeleton', 'mesh'];

  // frame = side of the square frame in server pixels; fit = scale at which the whole drawing fits
  const S = { sid: null, frame: 1000, fit: 1, work: [1, 1], t: { scale: 1, tx: 0, ty: 0 }, ok: false };

  /* ---------- helpers ---------- */
  async function call(path, opts) {
    let r;
    const quiet = path.endsWith('/frame') && opts && opts.method === 'PUT'; // dragging the frame calls this a lot
    if (!quiet) Doodlio.busy(1);
    try { r = await fetch(`${API}${path}`, opts); } catch { throw new Error('Cannot reach Doodlio. Is the server running?'); } finally { if (!quiet) Doodlio.busy(-1); }
    if (r.status === 204) return null;
    let body = null;
    try { body = await r.json(); } catch { /* not JSON */ }
    if (!r.ok) throw new Error(message(body, r.status));
    return body;
  }
  function message(body, status) {
    const d = body && body.detail;
    if (typeof d === 'string') return d;
    if (d && d.message) return d.message;
    if (Array.isArray(d) && d[0] && d[0].msg) return d[0].msg;
    return `Something went wrong (${status}).`;
  }
  const json = (method, obj) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(obj) });
  const bust = (name) => `${API}/sessions/${S.sid}/files/${name}?v=${Date.now()}`;

  function go(step) {
    STEPS.forEach((s) => { $('#' + s).hidden = s !== step; });
    const at = STEPS.indexOf(step);
    document.querySelectorAll('#crumbs span').forEach((c, i) => {
      c.classList.toggle('on', i === at); c.classList.toggle('done', i < at);
    });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  /* ---------- 1. choose: upload / draw / template ---------- */
  const pad = $('#pad'), ctx = pad.getContext('2d');
  let tab = 'upload', blob = null, color = '#2b211c', size = 6, erase = false, drawing = false;
  const undoStack = [];
  const blank = () => { ctx.fillStyle = '#fffdf6'; ctx.fillRect(0, 0, pad.width, pad.height); };
  blank();

  document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => showTab(t.dataset.pane)));
  function showTab(name) {
    tab = name;
    document.querySelectorAll('.tab').forEach((t) => t.setAttribute('aria-selected', t.dataset.pane === name));
    ['upload', 'draw', 'tpl'].forEach((p) => ($('#pane-' + p).hidden = p !== name));
    refresh();
  }
  function refresh() {
    $('#check').disabled = !(tab === 'upload' ? !!blob : tab === 'draw' ? undoStack.length > 0 : false);
  }

  const drop = $('#drop'), file = $('#file');
  function take(f) {
    // client-side checks give instant feedback; the server repeats every one of them
    if (!f) return;
    if (!TYPES.includes(f.type)) { $('#status').textContent = 'Please choose a PNG, JPG or WebP image.'; return; }
    if (f.size === 0) { $('#status').textContent = 'That file is empty.'; return; }
    if (f.size > MAX_BYTES) { $('#status').textContent = 'That image is bigger than 8 MB.'; return; }
    blob = f;
    $('#upImg').src = URL.createObjectURL(f);
    $('#upPreview').hidden = false;
    $('#status').textContent = '';
    refresh();
  }
  file.addEventListener('change', () => take(file.files[0]));
  ['dragover', 'dragenter'].forEach((e) => drop.addEventListener(e, (ev) => { ev.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach((e) => drop.addEventListener(e, () => drop.classList.remove('over')));
  drop.addEventListener('drop', (ev) => { ev.preventDefault(); take(ev.dataTransfer.files[0]); });

  const pos = (e) => { const r = pad.getBoundingClientRect(); return [(e.clientX - r.left) * pad.width / r.width, (e.clientY - r.top) * pad.height / r.height]; };
  pad.addEventListener('pointerdown', (e) => {
    pad.setPointerCapture(e.pointerId);
    undoStack.push(ctx.getImageData(0, 0, pad.width, pad.height));
    if (undoStack.length > 30) undoStack.shift();
    drawing = true;
    const [x, y] = pos(e);
    ctx.lineCap = ctx.lineJoin = 'round';
    ctx.strokeStyle = erase ? '#fffdf6' : color;
    ctx.lineWidth = erase ? 26 : size;
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 0.01, y); ctx.stroke();
    refresh();
  });
  pad.addEventListener('pointermove', (e) => { if (!drawing) return; const [x, y] = pos(e); ctx.lineTo(x, y); ctx.stroke(); });
  ['pointerup', 'pointercancel'].forEach((ev) => pad.addEventListener(ev, () => { drawing = false; }));
  document.querySelectorAll('.sw').forEach((s) => s.addEventListener('click', () => {
    document.querySelectorAll('.sw').forEach((x) => x.classList.remove('on')); s.classList.add('on');
    color = s.dataset.c; erase = false; $('#eraser').classList.remove('on');
  }));
  document.querySelectorAll('[data-size]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('[data-size]').forEach((x) => x.classList.remove('on')); b.classList.add('on');
    size = +b.dataset.size; erase = false; $('#eraser').classList.remove('on');
  }));
  $('#eraser').addEventListener('click', (e) => { erase = !erase; e.target.classList.toggle('on', erase); });
  $('#undo').addEventListener('click', () => { const s = undoStack.pop(); if (s) ctx.putImageData(s, 0, 0); refresh(); });
  $('#clear').addEventListener('click', () => { undoStack.length = 0; blank(); setGuide(null); refresh(); });

  function setGuide(url) {
    pad.style.backgroundImage = url ? `linear-gradient(#fffdf6d9,#fffdf6d9),url(${url})` : '';
    pad.style.backgroundSize = 'cover';
    $('#guideNote').hidden = !url;
    if (url) { ctx.clearRect(0, 0, pad.width, pad.height); undoStack.length = 0; } // guide shows through, is never exported
  }
  // a template can be traced on the pad, or used as it is (it then goes straight to framing)
  const useAsIs = (t) => fetch(t.url).then((r) => r.blob()).then((bl) => { showTab('upload'); take(new File([bl], `${t.name}.png`, { type: bl.type || 'image/png' })); });
  const trace = (t) => { showTab('draw'); setGuide(t.url); };
  fetch('api/templates').then((r) => r.json()).then((tpls) => {
    const el = $('#gal0'); el.innerHTML = '';
    tpls.forEach((t) => {
      const d = document.createElement('div'); d.className = 'gt';
      d.innerHTML = `<img src="${t.url}" alt="${t.name} template" loading="lazy"><b>${t.name}</b><div class="row"><button class="btn small ghost" data-a="trace">Trace it</button><button class="btn small mint" data-a="use">Use it</button></div>`;
      d.querySelector('[data-a=trace]').addEventListener('click', () => trace(t));
      d.querySelector('[data-a=use]').addEventListener('click', () => useAsIs(t));
      el.appendChild(d);
    });
    const q = new URLSearchParams(location.search), pick = tpls.find((t) => t.name === q.get('template'));
    if (pick) (q.get('use') ? useAsIs(pick) : trace(pick));
    else if (q.get('demo') && tpls[0]) useAsIs(tpls[0]); // Demo: the first sample drawing, as if it had been uploaded
  }).catch(() => {});

  const exportPad = () => new Promise((res) => {
    const out = document.createElement('canvas'); out.width = pad.width; out.height = pad.height;
    const c = out.getContext('2d'); c.fillStyle = '#fff'; c.fillRect(0, 0, out.width, out.height); c.drawImage(pad, 0, 0);
    out.toBlob(res, 'image/png');
  });

  $('#check').addEventListener('click', async () => {
    const btn = $('#check'); btn.disabled = true; $('#status').textContent = 'Opening your drawing…';
    try {
      if (S.sid) call(`/sessions/${S.sid}`, { method: 'DELETE' }).catch(() => {});
      const body = new FormData();
      body.append('file', tab === 'draw' ? await exportPad() : blob, 'drawing.png');
      const s = await call('/sessions', { method: 'POST', body });
      Object.assign(S, { sid: s.id, frame: s.frame_size, work: s.working_size, fit: s.default_transform.scale, t: { ...s.default_transform } });
      $('#status').textContent = '';
      openFrame();
    } catch (err) { $('#status').textContent = err.message; Doodlio.mascot.worry('Oops! Read the note on the page.'); }
    refresh();
  });

  /* ---------- 2. frame: move / resize / reset / continue ---------- */
  const fv = $('#fv'), fimg = $('#fimg'), zoom = $('#zoom');
  const MIN_Z = 0.25, MAX_Z = 6; // relative to "whole drawing fits"; the server allows 0.05..8
  const ptrs = new Map();
  let timer = null, seq = 0;

  const k = () => fv.clientWidth / S.frame;
  const clampT = () => {
    const t = S.t, [w, h] = S.work, keep = 80; // always keep a piece of the drawing in the frame
    t.scale = Math.min(S.fit * MAX_Z, Math.max(S.fit * MIN_Z, t.scale));
    t.tx = Math.min(S.frame - keep, Math.max(keep - w * t.scale, t.tx));
    t.ty = Math.min(S.frame - keep, Math.max(keep - h * t.scale, t.ty));
  };
  function paintFrame() {
    const kk = k(), z = S.t.scale / S.fit;
    fimg.style.transform = `translate(${S.t.tx * kk}px,${S.t.ty * kk}px) scale(${S.t.scale * kk})`;
    // slider: -100..100 on a log scale, 0 = "whole drawing fits"
    zoom.value = String(Math.round(100 * (z >= 1 ? Math.log(z) / Math.log(MAX_Z) : Math.log(z) / Math.log(1 / MIN_Z))));
  }
  function zoomAt(px, py, factor) { // px,py in frame coordinates; keeps that point fixed
    const t = S.t, s2 = Math.min(S.fit * MAX_Z, Math.max(S.fit * MIN_Z, t.scale * factor)), r = s2 / t.scale;
    t.tx = px - (px - t.tx) * r; t.ty = py - (py - t.ty) * r; t.scale = s2;
    changed();
  }
  function changed() { clampT(); paintFrame(); S.ok = false; $('#fcontinue').disabled = true; schedule(); }
  function schedule() { clearTimeout(timer); const my = ++seq; timer = setTimeout(() => push(my), 250); }

  async function push(my) {
    try {
      const r = await call(`/sessions/${S.sid}/frame`, json('PUT', S.t));
      if (my === seq) showReport(r); // otherwise a newer position is already on its way
    } catch (err) { if (my === seq) { $('#fstatus').textContent = err.message; $('#fcontinue').disabled = true; } }
  }
  const WARN = {
    cut_off: 'Part of the drawing touches the edge of the square. Make it smaller or move it so all of it fits.',
    too_small: 'The character is small. Make it bigger so it fills the square.',
    multiple_drawings: 'There is more than one drawing in the square. Frame one character at a time.',
    background_in_frame: 'The edge of the paper is inside the square. Make the drawing bigger until the paper edge is outside, and keep the whole character in.',
  };
  function showReport(r) {
    const w = r.report.warnings.map((c) => WARN[c] || c);
    if (r.report.empty) w.unshift('The square is empty. Move the drawing into it.');
    $('#fwarn').textContent = w.join(' ');
    $('#fstatus').textContent = '';
    S.ok = r.can_continue;
    $('#fcontinue').disabled = !r.can_continue;
  }
  function openFrame() {
    $('#fwarn').textContent = ''; $('#fstatus').textContent = '';
    fimg.onload = () => { fimg.style.width = S.work[0] + 'px'; fimg.style.height = S.work[1] + 'px'; go('frame'); changed(); fv.focus(); };
    fimg.src = bust('working.png');
  }

  fv.addEventListener('pointerdown', (e) => { fv.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]); });
  fv.addEventListener('pointermove', (e) => {
    if (!ptrs.has(e.pointerId)) return;
    const before = [...ptrs.values()], prev = ptrs.get(e.pointerId), kk = k();
    ptrs.set(e.pointerId, [e.clientX, e.clientY]);
    if (ptrs.size === 1) { S.t.tx += (e.clientX - prev[0]) / kk; S.t.ty += (e.clientY - prev[1]) / kk; changed(); }
    else if (ptrs.size === 2) { // pinch: zoom about the midpoint
      const now = [...ptrs.values()];
      const d0 = Math.hypot(before[0][0] - before[1][0], before[0][1] - before[1][1]);
      const d1 = Math.hypot(now[0][0] - now[1][0], now[0][1] - now[1][1]), r = fv.getBoundingClientRect();
      if (d0 > 0) zoomAt(((now[0][0] + now[1][0]) / 2 - r.left) / kk, ((now[0][1] + now[1][1]) / 2 - r.top) / kk, d1 / d0);
    }
  });
  ['pointerup', 'pointercancel'].forEach((ev) => fv.addEventListener(ev, (e) => ptrs.delete(e.pointerId)));
  fv.addEventListener('wheel', (e) => {
    e.preventDefault(); const r = fv.getBoundingClientRect(), kk = k();
    zoomAt((e.clientX - r.left) / kk, (e.clientY - r.top) / kk, Math.exp(-e.deltaY * 0.0015));
  }, { passive: false });
  fv.addEventListener('keydown', (e) => {
    const step = e.shiftKey ? 50 : 10, c = S.frame / 2;
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[e.key]) { e.preventDefault(); S.t.tx += moves[e.key][0]; S.t.ty += moves[e.key][1]; changed(); }
    else if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomAt(c, c, 1.1); }
    else if (e.key === '-') { e.preventDefault(); zoomAt(c, c, 1 / 1.1); }
  });
  $('#fzin').addEventListener('click', () => zoomAt(S.frame / 2, S.frame / 2, 1.15));
  $('#fzout').addEventListener('click', () => zoomAt(S.frame / 2, S.frame / 2, 1 / 1.15));
  zoom.addEventListener('input', () => {
    const v = +zoom.value / 100, target = S.fit * (v >= 0 ? Math.pow(MAX_Z, v) : Math.pow(1 / MIN_Z, v));
    const c = S.frame / 2; zoomAt(c, c, target / S.t.scale);
  });
  $('#freset').addEventListener('click', () => { // back to "whole image, centred"
    const [w, h] = S.work; S.t = { scale: S.fit, tx: (S.frame - w * S.fit) / 2, ty: (S.frame - h * S.fit) / 2 }; changed();
  });
  $('#fback').addEventListener('click', () => go('choose'));
  window.addEventListener('resize', () => { if (!$('#frame').hidden) paintFrame(); });

  $('#fcontinue').addEventListener('click', async () => {
    const b = $('#fcontinue'); b.disabled = true; $('#fstatus').textContent = 'Asking Meta’s pose model to find the skeleton…';
    try {
      clearTimeout(timer); seq++; // make sure the server holds exactly the frame the child is looking at
      showReport(await call(`/sessions/${S.sid}/frame`, json('PUT', S.t)));
      if (!S.ok) throw new Error('Fix the framing first.');
      await call(`/sessions/${S.sid}/process`, { method: 'POST' });
      await openSkeleton();
      $('#fstatus').textContent = '';
    } catch (err) { $('#fstatus').textContent = err.message; b.disabled = !S.ok; Doodlio.mascot.worry('Oops! Read the note on the page.'); }
  });

  /* ---------- 3. skeleton: preview, drag to correct, confirm ---------- */
  const svg = $('#sksvg'), NS = 'http://www.w3.org/2000/svg';
  let sk = null, dragging = null;
  async function openSkeleton() {
    $('#skimg').src = bust('framed.png');
    render(await call(`/sessions/${S.sid}/skeleton`));
    go('skeleton');
    Doodlio.mascot.say('Drag any dot that is in the wrong place.');
  }
  function render(state) {
    sk = state.skeleton;
    svg.innerHTML = '';
    const byName = Object.fromEntries(sk.joints.map((j) => [j.name, j]));
    sk.joints.forEach((j) => {
      if (!j.parent) return;
      const p = byName[j.parent], l = document.createElementNS(NS, 'line');
      l.setAttribute('class', 'bone'); l.dataset.child = j.name;
      l.setAttribute('x1', p.x); l.setAttribute('y1', p.y); l.setAttribute('x2', j.x); l.setAttribute('y2', j.y);
      svg.appendChild(l);
    });
    sk.joints.forEach((j) => {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('class', `jt ${j.status}`); c.setAttribute('cx', j.x); c.setAttribute('cy', j.y); c.setAttribute('r', 15);
      c.dataset.joint = j.name; c.dataset.status = j.status;
      const t = document.createElementNS(NS, 'title'); t.textContent = `${j.name.replace('_', ' ')} (${j.status})`; c.appendChild(t);
      svg.appendChild(c);
    });
    const bad = state.blockers || [];
    $('#skwarn').textContent = bad.length ? `Some joints are marked missing (${bad.join(', ')}). Drag them to the right place, or press Looks right if they are fine.` : '';
    const v = state.validation || {};
    $('#skreview').hidden = !(v.needs_review && !S.reviewSeen);
    $('#skinfo').textContent = `Joints from: ${state.pose_estimator}.` + (v.validated === false ? ' Limb checking is not switched on yet.' : '');
  }
  svg.addEventListener('pointerdown', (e) => {
    const j = e.target.closest && e.target.closest('.jt'); if (!j) return;
    dragging = j; svg.setPointerCapture(e.pointerId); e.preventDefault();
  });
  const toFrame = (e) => { const p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; return p.matrixTransform(svg.getScreenCTM().inverse()); };
  svg.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const p = toFrame(e), x = Math.min(S.frame - 1, Math.max(0, p.x)), y = Math.min(S.frame - 1, Math.max(0, p.y));
    const me = dragging.dataset.joint;
    dragging.setAttribute('cx', x); dragging.setAttribute('cy', y);
    svg.querySelectorAll('.bone').forEach((l) => {
      if (l.dataset.child === me) { l.setAttribute('x2', x); l.setAttribute('y2', y); }
      if (byParent(l.dataset.child) === me) { l.setAttribute('x1', x); l.setAttribute('y1', y); }
    });
  });
  const byParent = (child) => sk.joints.find((q) => q.name === child).parent;
  const release = async () => {
    if (!dragging) return;
    const j = dragging; dragging = null;
    try {
      render(await call(`/sessions/${S.sid}/skeleton`, json('PUT', { moves: { [j.dataset.joint]: [+j.getAttribute('cx'), +j.getAttribute('cy')] } })));
      $('#skstatus').textContent = '';
    } catch (err) { $('#skstatus').textContent = err.message; Doodlio.mascot.worry('Oops! Read the note on the page.'); }
  };
  svg.addEventListener('pointerup', release);
  svg.addEventListener('pointercancel', release);
  $('#skback').addEventListener('click', () => go('frame'));
  $('#skfine').addEventListener('click', () => { S.reviewSeen = true; $('#skreview').hidden = true; });
  $('#skretry').addEventListener('click', () => $('#startover').click());
  $('#skok').addEventListener('click', async () => {
    try {
      render(await call(`/sessions/${S.sid}/skeleton`, json('PUT', { confirm_all: true })));
      $('#skstatus').textContent = '';
      openMesh();
    } catch (err) { $('#skstatus').textContent = err.message; Doodlio.mascot.worry('Oops! Read the note on the page.'); }
  });

  /* ---------- 4. mesh over body (Meta's mesh + bone binding; no animation) ---------- */
  let view = 'mesh_overlay.png';
  function openMesh() { go('mesh'); }
  function showView(name) {
    view = name;
    $('#vwire').setAttribute('aria-selected', name === 'mesh_overlay.png');
    $('#vbind').setAttribute('aria-selected', name === 'mesh_binding.png');
    const img = new Image(); img.alt = name === 'mesh_overlay.png' ? 'The mesh over your drawing' : 'Which bone each triangle follows';
    img.src = bust(name); $('#meshprev').replaceChildren(img);
  }
  $('#vwire').addEventListener('click', () => showView('mesh_overlay.png'));
  $('#vbind').addEventListener('click', () => showView('mesh_binding.png'));
  $('#meback').addEventListener('click', () => go('skeleton'));
  $('#mego').addEventListener('click', async () => {
    const b = $('#mego'); b.disabled = true; $('#mestatus').textContent = 'Building the mesh and binding it to the bones. This takes a few seconds…';
    try {
      await call(`/sessions/${S.sid}/mesh`, json('POST', {}));
      for (;;) {
        await new Promise((r) => setTimeout(r, 1000));
        const m = await call(`/sessions/${S.sid}/mesh`);
        if (m.status === 'done') {
          const u = m.summary;
          $('#meshinfo').textContent = `${u.triangles} triangles on ${u.vertices} points. ` +
            (u.bones_without_triangles.length ? `No triangles for: ${u.bones_without_triangles.join(', ')}. ` : '') +
            (u.unbound_triangles ? `${u.unbound_triangles} triangle(s) no bone reaches.` : '');
          $('#vwire').disabled = $('#vbind').disabled = false;
          Doodlio.mascot.cheer('Your character has a mesh! Give it a name and save it.');
          showView(view); $('#mestatus').textContent = 'Done!'; $('#savebox').hidden = false;
          const r = $('#mego').getBoundingClientRect(); Doodlio.confetti(r.left + r.width / 2, r.top, 40); break;
        }
        if (m.status === 'error') throw new Error(m.error ? m.error.message : 'Building the mesh failed.');
      }
    } catch (err) { $('#mestatus').textContent = err.message; Doodlio.mascot.worry('Oops! Read the note on the page.'); }
    b.disabled = false;
  });
  $('#csave').addEventListener('click', async () => {
    try {
      const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = bust('framed.png'); });
      const c = document.createElement('canvas'); c.width = c.height = 320; c.getContext('2d').drawImage(img, 0, 0, 320, 320);
      const saved = Doodlio.chars.add({ name: $('#cname').value.trim() || 'My character', thumb: c.toDataURL('image/jpeg', 0.85) });
      $('#cstatus').textContent = saved ? 'Saved! It is in My Characters, on this device.' : 'This device has no room left to save it. Delete an older character first.';
      if (saved) { $('#cgo').hidden = false; $('#csave').disabled = true; Doodlio.mascot.cheer('Saved! Meet it in My Characters.'); }
    } catch { $('#cstatus').textContent = 'Could not save it. Is the session still open?'; }
  });
  $('#startover').addEventListener('click', async () => {
    if (S.sid) await call(`/sessions/${S.sid}`, { method: 'DELETE' }).catch(() => {});
    S.sid = null; S.reviewSeen = false; blob = null; $('#upPreview').hidden = true; file.value = '';
    $('#meshprev').innerHTML = '<span class="hint">Press “Build mesh” to wrap Meta\'s mesh around the drawing.</span>';
    $('#meshinfo').textContent = ''; $('#vwire').disabled = $('#vbind').disabled = true;
    $('#savebox').hidden = true; $('#csave').disabled = false; $('#cgo').hidden = true; $('#cname').value = '';
    refresh(); go('choose');
  });

  showTab('upload');
})();
