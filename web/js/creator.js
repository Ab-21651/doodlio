(() => {
  const $ = (s) => document.querySelector(s);
  const pad = $('#pad'), ctx = pad.getContext('2d');
  let tab = 'upload', blob = null, color = '#241b3a', size = 6, erase = false, drawing = false;
  const undoStack = [];

  const blank = () => { ctx.fillStyle = '#fffdf6'; ctx.fillRect(0, 0, pad.width, pad.height); };
  blank();

  /* tabs */
  document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => showTab(t.dataset.pane)));
  function showTab(name) {
    tab = name;
    document.querySelectorAll('.tab').forEach((t) => t.setAttribute('aria-selected', t.dataset.pane === name));
    ['upload', 'draw', 'tpl'].forEach((p) => ($('#pane-' + p).hidden = p !== name));
    refresh();
  }
  function refresh() {
    const ready = tab === 'upload' ? !!blob : tab === 'draw' ? undoStack.length > 0 : false;
    $('#check').disabled = !ready;
  }

  /* upload */
  const drop = $('#drop'), file = $('#file');
  const take = (f) => {
    if (!f || !f.type.startsWith('image/')) { $('#status').textContent = 'Please choose an image file.'; return; }
    blob = f;
    $('#upImg').src = URL.createObjectURL(f);
    $('#upPreview').hidden = false;
    $('#status').textContent = '';
    refresh();
  };
  file.addEventListener('change', () => take(file.files[0]));
  ['dragover', 'dragenter'].forEach((e) => drop.addEventListener(e, (ev) => { ev.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach((e) => drop.addEventListener(e, () => drop.classList.remove('over')));
  drop.addEventListener('drop', (ev) => { ev.preventDefault(); take(ev.dataTransfer.files[0]); });

  /* drawing */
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
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + .01, y); ctx.stroke();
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
    // transparent canvas so the guide shows through but is never exported
    if (url) { ctx.clearRect(0, 0, pad.width, pad.height); undoStack.length = 0; }
  }

  /* templates */
  let tpls = [];
  fetch('api/templates').then((r) => r.json()).then((t) => { tpls = t; render($('#gal0'), true); }).catch(() => {});
  function render(el, full) {
    el.innerHTML = '';
    tpls.forEach((t) => {
      const b = document.createElement('button');
      b.innerHTML = `<img src="${t.url}" alt="${t.name} template" loading="lazy">${t.name}`;
      b.addEventListener('click', () => useTemplate(t, full));
      el.appendChild(b);
    });
  }
  function useTemplate(t) {
    showTab('draw'); setGuide(t.url);
    window.scrollTo({ top: $('#choose').offsetTop - 80, behavior: 'smooth' });
  }

  /* check */
  const CAN_EXPORT = () => new Promise((res) => {
    const out = document.createElement('canvas'); out.width = pad.width; out.height = pad.height;
    const c = out.getContext('2d'); c.fillStyle = '#fff'; c.fillRect(0, 0, out.width, out.height); c.drawImage(pad, 0, 0);
    out.toBlob(res, 'image/png');
  });
  $('#check').addEventListener('click', async () => {
    const btn = $('#check'); btn.disabled = true; $('#status').textContent = 'Looking at your character…';
    try {
      const body = new FormData();
      body.append('file', tab === 'draw' ? await CAN_EXPORT() : blob, 'drawing.png');
      const r = await fetch('api/analyze', { method: 'POST', body });
      if (!r.ok) throw new Error((await r.json()).detail || 'Something went wrong');
      show(await r.json());
      $('#status').textContent = '';
    } catch (err) { $('#status').textContent = err.message; }
    btn.disabled = false;
  });

  function show(d) {
    $('#result').hidden = false;
    const prev = $('#resPrev'), txt = $('#resText'), retry = $('#retry');
    prev.innerHTML = '';
    if (d.accepted) {
      retry.hidden = true;
      const img = new Image(); img.alt = 'Your character cut out'; img.src = d.cutout; prev.appendChild(img);
      img.onload = () => d.tips.forEach(([x, y], i) => {
        const dot = document.createElement('span'); dot.className = 'dot'; dot.title = 'limb end';
        dot.style.left = (img.offsetLeft + x * img.width) + 'px'; dot.style.top = (img.offsetTop + y * img.height) + 'px';
        dot.style.animationDelay = i * 150 + 'ms'; prev.appendChild(dot);
      });
      txt.innerHTML = `<div class="verdict ok">Great character! ✅</div><p>${d.message} We found <b>${d.limbs}</b> limbs (${d.arms} arms, ${d.legs} legs); the pink dots mark where they end.</p>
        <p class="hint">Next: Doodlio builds the bendable skeleton from your drawing, and then your webcam moves it.</p>
        <div class="actions"><button class="btn" disabled>Build skeleton <span class="soon">Coming soon</span></button><button class="btn ghost" id="again">Try another</button></div>`;
    } else {
      prev.innerHTML = '<div style="font-size:4rem">🗑️</div>';
      txt.innerHTML = `<div class="verdict bad">Hmm, let's try again</div><p>${d.message}</p>
        <div class="discard"><b>We threw this drawing away.</b> It was only checked in memory and has not been saved anywhere.</div>
        <div class="actions"><button class="btn ghost" id="again">Draw or upload a new one</button></div>`;
      retry.hidden = false; render($('#gal1'), false);
    }
    const again = $('#again'); if (again) again.addEventListener('click', () => { $('#result').hidden = true; window.scrollTo({ top: 0, behavior: 'smooth' }); });
    $('#result').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  showTab('upload');
})();
