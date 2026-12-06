/* Shared bits for every Doodlio page: nav, footer, small animations, loading toys and the "My Characters" store. */
(() => {
  const PAGES = [
    ['index.html', '🏠', 'Home'], ['characters.html', '✏️', 'My Characters'], ['templates.html', '🎨', 'Templates'],
  ];
  const here = location.pathname.split('/').pop() || 'index.html';
  const COLORS = ['#8E3B46', '#DAC2B2', '#707B6D', '#E3A63B', '#F7F2E0', '#8E3B46']; // the palette and its marigold accent
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const $$ = (s) => document.querySelectorAll(s);

  /* ---------- characters saved on this device ---------- */
  const store = {
    get(k, d) { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } },
  };
  const chars = {
    all: () => store.get('doodlio.characters', []),
    add(c) { const a = chars.all(); a.unshift({ id: 'c' + Date.now().toString(36), at: Date.now(), ...c }); return store.set('doodlio.characters', a) ? a[0] : null; },
    remove(id) { store.set('doodlio.characters', chars.all().filter((c) => c.id !== id)); },
    rename(id, name) { store.set('doodlio.characters', chars.all().map((c) => (c.id === id ? { ...c, name } : c))); },
  };

  /* ---------- nav + footer ---------- */
  const nav = document.getElementById('nav');
  if (nav) {
    nav.innerHTML = `<div class="wrap navin">
      <a class="brand" href="index.html" aria-label="Doodlio home"><span class="mark">✏️</span><b>Doodlio</b></a>
      <div class="links">${PAGES.map(([h, e, t]) => `<a href="${h}"${h === here ? ' class="on" aria-current="page"' : ''}><span aria-hidden="true">${e}</span> ${t}</a>`).join('')}</div>
      <div class="right"><a class="btn yellow demo" href="creator.html?demo=1" data-pop>✨ Demo</a>
        <button class="help" id="trail" type="button" aria-label="Sparkle trail" title="Sparkle trail on / off">🪄</button>
        <a class="help" href="index.html#how" aria-label="How it works">?</a></div>
    </div>`;
  }
  const ico = document.createElement('link'); ico.rel = 'icon'; // no favicon file: an emoji keeps the tab and the console clean
  ico.href = "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>✏️</text></svg>";
  document.head.appendChild(ico);
  const foot = document.getElementById('foot');
  if (foot) {
    foot.innerHTML = `<div class="wrap"><p><a href="#">Privacy</a> · <a href="#">Terms</a> · <a href="#">Contact</a></p>
      <p>University project, FAST NUCES FYP 2026. Abdullah Attique, Minahil Rizwan, Talha Akram. Supervisor: Ahmad Raza.</p></div>`;
  }

  /* ---------- scroll reveal, tilt, mascot eyes ---------- */
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } }), { threshold: 0.12 });
  $$('.rev').forEach((el, i) => { el.style.transitionDelay = (i % 4) * 80 + 'ms'; io.observe(el); });

  if (!reduced) {
    $$('[data-tilt]').forEach((el) => {
      el.addEventListener('pointermove', (e) => {
        const r = el.getBoundingClientRect();
        el.style.setProperty('--rx', ((e.clientX - r.left) / r.width - 0.5) * 10 + 'deg');
        el.style.setProperty('--ry', (0.5 - (e.clientY - r.top) / r.height) * 10 + 'deg');
      });
      el.addEventListener('pointerleave', () => { el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg'); });
    });
    addEventListener('pointermove', (e) => $$('.mascot, .pal .face').forEach((m) => {
      const r = m.getBoundingClientRect(), dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2), d = Math.hypot(dx, dy) || 1;
      m.querySelectorAll('.pupil').forEach((p) => { p.style.transform = `translate(${(dx / d) * 4}px,${(dy / d) * 4}px)`; });
    }), { passive: true });
  }

  /* ---------- confetti on happy moments ---------- */
  function confetti(x, y, n = 26) {
    if (reduced) return;
    for (let i = 0; i < n; i++) {
      const s = document.createElement('i'), a = Math.random() * Math.PI * 2, v = 60 + Math.random() * 130;
      s.className = 'cf';
      s.style.cssText = `left:${x}px;top:${y}px;background:${COLORS[i % COLORS.length]};--dx:${Math.cos(a) * v}px;--dy:${Math.sin(a) * v - 60}px;--rot:${Math.random() * 720 - 360}deg`;
      document.body.appendChild(s);
      s.addEventListener('animationend', () => s.remove());
    }
  }
  document.addEventListener('click', (e) => { const b = e.target.closest && e.target.closest('[data-pop]'); if (b) confetti(e.clientX, e.clientY, 14); });

  /* ---------- fun facts for ages 6-12: a big picture, one short line, sometimes a "Try it!" ----------
     They pop up on their own at calm moments (and when you press the mascot), matched to the step
     the child is on: drawing tips while framing, the body at the skeleton, movement at the mesh. */
  const TOPICS = {
    body: { label: 'Your body', icon: '🦴', color: '#ECD9CF' },
    animals: { label: 'Animals', icon: '🐾', color: '#DCDDCB' },
    drawing: { label: 'Drawing', icon: '✏️', color: '#EBE0CE' },
    moving: { label: 'Moving pictures', icon: '🎬', color: '#E8E4D9' },
  };
  const FACTS = [
    { id: 'b1', tag: 'body', pic: '🦴', text: 'You have more than 200 bones!' },
    { id: 'b2', tag: 'body', pic: '👶🦴', text: 'Babies have even more bones than grown-ups!' },
    { id: 'b3', tag: 'body', pic: '👂', text: 'Your smallest bone is inside your ear.' },
    { id: 'b4', tag: 'body', pic: '🦵', text: 'Your biggest bone is in your leg.' },
    { id: 'b5', tag: 'body', pic: '🦵🚪', text: 'Your knee bends like a door.', act: 'Bend your knee!' },
    { id: 'b6', tag: 'body', pic: '🙆', text: 'Your shoulder can swing in a big circle.', act: 'Make a big arm circle!' },
    { id: 'b7', tag: 'body', pic: '💪', text: 'Muscles pull your bones to make you move.', act: 'Make a muscle!' },
    { id: 'b8', tag: 'body', pic: '✊❤️', text: 'Your heart is about as big as your fist.', act: 'Make a fist!' },
    { id: 'b9', tag: 'body', pic: '🤸', text: 'Your arms stretch as wide as you are tall!', act: 'Stretch out wide!' },
    { id: 'b10', tag: 'body', pic: '🖐️', text: 'Each hand has 27 bones.', act: 'Wiggle your fingers!' },
    { id: 'a1', tag: 'animals', pic: '🦒', text: 'A giraffe has 7 neck bones, just like you!' },
    { id: 'a2', tag: 'animals', pic: '🐙', text: 'An octopus has no bones at all!' },
    { id: 'a3', tag: 'animals', pic: '🦈', text: 'A shark’s skeleton is bendy, like your ears!', act: 'Bend your ear gently!' },
    { id: 'a4', tag: 'animals', pic: '🐍', text: 'A snake has hundreds of bones!' },
    { id: 'a5', tag: 'animals', pic: '🐦', text: 'Birds have light bones to help them fly.' },
    { id: 'd1', tag: 'drawing', pic: '⭕🙂', text: 'A circle makes a great head!' },
    { id: 'd2', tag: 'drawing', pic: '✏️📏', text: 'Straight lines make arms and legs.' },
    { id: 'd3', tag: 'drawing', pic: '🔺🟦⭕', text: 'Every drawing starts with simple shapes.' },
    { id: 'd4', tag: 'drawing', pic: '🖍️⬛', text: 'Draw big and dark so Doodlio can see it!' },
    { id: 'd5', tag: 'drawing', pic: '🧍✌️✌️', text: 'Remember: 2 arms and 2 legs!' },
    { id: 'm1', tag: 'moving', pic: '🎬🖼️', text: 'Cartoons are lots of pictures shown very fast!' },
    { id: 'm2', tag: 'moving', pic: '📖💨', text: 'Flip a book of drawings and they move!', act: 'Try a flip book at home!' },
    { id: 'm3', tag: 'moving', pic: '🧍🦴', text: 'Your drawing gets a skeleton, just like you!' },
    { id: 'm4', tag: 'moving', pic: '🕸️', text: 'A mesh is a net that helps your drawing bend.' },
  ];
  const seen = new Set(store.get('doodlio.factsSeen', []));
  function pickFact(tag) {
    let pool = FACTS.filter((f) => !tag || f.tag === tag);
    let fresh = pool.filter((f) => !seen.has(f.id));
    if (!fresh.length) { pool.forEach((f) => seen.delete(f.id)); fresh = pool; } // saw them all: start again
    const f = fresh[Math.floor(Math.random() * fresh.length)];
    seen.add(f.id); store.set('doodlio.factsSeen', [...seen]);
    return f;
  }
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const emojiCount = (s) => (window.Intl && Intl.Segmenter ? [...new Intl.Segmenter().segment(s)].length : Math.ceil([...s].length / 2));
  function factHTML(f, small = false) {
    const tp = TOPICS[f.tag];
    return `<div class="fact${small ? ' small' : ''}" style="--fc:${tp.color}">
      <div class="fpic" data-n="${Math.min(3, emojiCount(f.pic))}" aria-hidden="true">${f.pic}</div>
      <div class="ftxt"><span class="ftag">${tp.icon} ${tp.label}</span><p>${esc(f.text)}</p>${f.act ? `<span class="fact-act">👉 ${esc(f.act)}</span>` : ''}</div>
    </div>`;
  }
  function speak(text) {
    try {
      if (!('speechSynthesis' in window)) return;
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text); u.rate = 0.9; u.pitch = 1.15; speechSynthesis.speak(u);
    } catch { /* no voice here: the card still shows */ }
  }
  const nextTip = () => pickFact();

  /* ---------- Doodle, the corner mascot: cheers, worries and chats ---------- */
  const mascot = (() => {
    const pal = document.createElement('div');
    if (here === 'index.html' || here === '') return { say() {}, cheer() {}, worry() {} }; // the home page has its own big mascot
    pal.className = 'pal'; pal.dataset.mood = 'happy';
    pal.innerHTML = '<div class="say" role="status" aria-live="polite"></div><button class="face" type="button" aria-label="Doodle the mascot. Press me for a fun fact."><span class="eye"><i class="pupil"></i></span><span class="eye"><i class="pupil"></i></span><span class="smile"></span></button>';
    document.body.appendChild(pal);
    const bubble = pal.querySelector('.say'); let t = null;
    const api = {
      say(text, mood = 'happy', ms = 4600) {
        clearTimeout(t); pal.dataset.mood = mood; bubble.textContent = text; pal.classList.add('talk');
        t = setTimeout(() => { pal.classList.remove('talk'); pal.dataset.mood = 'happy'; }, ms);
      },
      cheer(text) { api.say(text, 'cheer'); },
      worry(text) { api.say(text, 'worried'); },
    };
    pal.querySelector('.face').addEventListener('click', () => { pal.classList.remove('talk'); facts.show(null, { force: true }); });
    if (!sessionStorage.getItem('doodlio.hello')) { try { sessionStorage.setItem('doodlio.hello', '1'); } catch { /* fine */ } setTimeout(() => api.say('Hi! I’m Doodle. Press me for a fun fact.'), 900); }
    return api;
  })();

  /* ---------- the fact card: pops up by itself at calm moments, on every page and screen size ---------- */
  const facts = (() => {
    const FIRST_MS = 15000, EVERY_MS = 70000, MIN_GAP_MS = 30000, SHOW_MS = 10000;
    const hasPal = !!document.querySelector('.pal');
    let card = null, hideT = null, lastTouch = Date.now(), holding = false;
    const lastAt = () => +(sessionStorage.getItem('doodlio.factAt') || 0);
    const markShown = () => { try { sessionStorage.setItem('doodlio.factAt', String(Date.now())); } catch { /* fine */ } };
    ['pointerdown', 'keydown'].forEach((ev) => addEventListener(ev, () => { lastTouch = Date.now(); }, { passive: true, capture: true }));
    const calm = () =>
      !document.hidden && busyN === 0 && !document.querySelector('#fidget.on') && Date.now() - lastTouch > 1500 &&
      !(document.activeElement && /^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)); // never while typing a name
    function build() {
      card = document.createElement('aside'); card.id = 'factpop'; card.className = hasPal ? 'above-pal' : '';
      card.setAttribute('role', 'status'); card.setAttribute('aria-live', 'polite');
      card.innerHTML = `<div class="fhead"><b>Did you know?</b>
          <button type="button" class="fsay" aria-label="Read it to me">🔊</button>
          <button type="button" class="fx" aria-label="Close">✕</button></div><div class="fbody"></div>
        <button type="button" class="fmore">Another one ➜</button>`;
      document.body.appendChild(card);
      card.querySelector('.fx').addEventListener('click', hide);
      card.querySelector('.fmore').addEventListener('click', () => show(card.dataset.tag || null, { force: true }));
      card.querySelector('.fsay').addEventListener('click', () => speak(card.dataset.say || ''));
      card.addEventListener('pointerenter', () => { holding = true; clearTimeout(hideT); }); // reading: stay open
      card.addEventListener('pointerleave', () => { holding = false; clearTimeout(hideT); hideT = setTimeout(hide, 4000); });
    }
    function hide() { if (card) card.classList.remove('on'); clearTimeout(hideT); }
    function show(tag, { force = false, when = null, gap = MIN_GAP_MS } = {}) {
      if (!force && (!calm() || Date.now() - lastAt() < gap || (when && !when()))) return false;
      if (!card) build();
      const f = pickFact(tag);
      card.dataset.tag = tag || ''; card.dataset.say = f.text + (f.act ? ' ' + f.act : '');
      card.querySelector('.fbody').innerHTML = factHTML(f);
      card.classList.remove('on'); void card.offsetWidth; card.classList.add('on'); // replay the pop-in
      markShown(); clearTimeout(hideT);
      if (!holding) hideT = setTimeout(hide, SHOW_MS);
      return true;
    }
    // on their own: the first one soon after the page opens, then now and then while the child is around
    setTimeout(function tick() { show(null); setTimeout(tick, EVERY_MS); }, Math.max(FIRST_MS, MIN_GAP_MS - (Date.now() - lastAt())));
    return { show, hide };
  })();

  /* ---------- the toy card: fidget spinner or bubble pop, plus a tip, if the server takes a moment ---------- */
  let busyN = 0, pill = null, showTimer = null, hideTimer = null;
  const toys = (() => {
    let card = null, svg = null, rot = null, count = null, tipEl = null, sea = null, popCount = null;
    let angle = 0, vel = 0, total = 0, raf = 0, last = 0, spins = 0, dragging = null, tipTimer = null, bubTimer = null, popped = 0;
    const build = () => {
      card = document.createElement('div'); card.id = 'fidget';
      card.innerHTML = `<div class="tt" role="group" aria-label="Pick a toy"><button type="button" data-t="spin" class="on">🌀 Spin</button><button type="button" data-t="pop">🫧 Pop</button></div>
        <div class="toy" data-toy="spin"><svg viewBox="-60 -60 120 120" tabindex="0" role="img" aria-label="Fidget spinner. Drag to spin it.">
          <g id="fsp"><g stroke="#3A3D3A" stroke-width="3.5" stroke-linejoin="round">
            <path d="M0 0 L0 -34" stroke-width="22" stroke-linecap="round"/><path d="M0 0 L29.4 17" stroke-width="22" stroke-linecap="round"/><path d="M0 0 L-29.4 17" stroke-width="22" stroke-linecap="round"/>
            <path d="M0 0 L0 -34" stroke-width="16" stroke-linecap="round" stroke="#8E3B46"/><path d="M0 0 L29.4 17" stroke-width="16" stroke-linecap="round" stroke="#DAC2B2"/><path d="M0 0 L-29.4 17" stroke-width="16" stroke-linecap="round" stroke="#707B6D"/>
            <circle r="13" fill="#F7F2E0"/><circle r="5" fill="#3A3D3A"/>
            <circle cx="0" cy="-34" r="5" fill="#F7F2E0"/><circle cx="29.4" cy="17" r="5" fill="#F7F2E0"/><circle cx="-29.4" cy="17" r="5" fill="#F7F2E0"/>
          </g></g></svg><small class="cnt">Spins: 0 · drag, flick or press Space</small></div>
        <div class="toy" data-toy="pop" hidden><div class="sea" aria-label="Bubbles. Pop them!"></div><small class="cnt2">Popped: 0 · tap the bubbles</small></div>
        <div class="tip" aria-live="polite"></div>`;
      document.body.appendChild(card);
      svg = card.querySelector('svg'); rot = card.querySelector('#fsp'); count = card.querySelector('.cnt');
      sea = card.querySelector('.sea'); popCount = card.querySelector('.cnt2'); tipEl = card.querySelector('.tip');
      card.querySelectorAll('.tt button').forEach((b) => b.addEventListener('click', () => {
        card.querySelectorAll('.tt button').forEach((x) => x.classList.toggle('on', x === b));
        card.querySelectorAll('.toy').forEach((x) => { x.hidden = x.dataset.toy !== b.dataset.t; });
        if (b.dataset.t === 'pop') startBubbles(); else stopBubbles();
      }));
      const ang = (e) => { const r = svg.getBoundingClientRect(); return Math.atan2(e.clientY - (r.top + r.height / 2), e.clientX - (r.left + r.width / 2)) * 180 / Math.PI; };
      svg.addEventListener('pointerdown', (e) => { svg.setPointerCapture(e.pointerId); dragging = { a: ang(e), t: performance.now() }; vel = 0; e.preventDefault(); });
      svg.addEventListener('pointermove', (e) => {
        if (!dragging) return;
        const a = ang(e); let d = a - dragging.a; if (d > 180) d -= 360; if (d < -180) d += 360;
        const t = performance.now(), dt = Math.max(1, t - dragging.t);
        turn(d); vel = 0.6 * vel + 0.4 * (d / dt * 16); dragging = { a, t };
      });
      const up = () => { dragging = null; };
      svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
      svg.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); vel += 14; } });
      sea.addEventListener('pointerdown', (e) => { const b = e.target.closest('.bub'); if (b) pop(b, e); });
    };
    function turn(d) {
      angle += d; total += Math.abs(d);
      const n = Math.floor(total / 360);
      if (n > spins) { spins = n; count.textContent = `Spins: ${spins} · drag, flick or press Space`; if (spins % 10 === 0) { const r = svg.getBoundingClientRect(); confetti(r.left + r.width / 2, r.top, 18); } }
      rot.setAttribute('transform', `rotate(${angle})`);
    }
    function loop(now) {
      const dt = Math.min(48, now - (last || now)) / 16; last = now;
      if (!dragging && Math.abs(vel) > 0.02) { turn(vel * dt); vel *= Math.pow(0.985, dt); }
      raf = card.classList.contains('on') ? requestAnimationFrame(loop) : 0;
    }
    function spawn() {
      if (sea.querySelectorAll('.bub').length > 9) return;
      const b = document.createElement('i'), s = 24 + Math.random() * 22;
      b.className = 'bub'; b.style.cssText = `width:${s}px;height:${s}px;left:${Math.random() * (sea.clientWidth - s)}px;background:${COLORS[Math.floor(Math.random() * COLORS.length)]};animation-duration:${3.6 + Math.random() * 2}s`;
      b.addEventListener('animationend', () => b.remove());
      sea.appendChild(b);
    }
    function pop(b, e) {
      if (b.classList.contains('gone')) return;
      b.classList.add('gone'); setTimeout(() => b.remove(), 220);
      popped++; popCount.textContent = `Popped: ${popped} · tap the bubbles`;
      if (popped % 10 === 0) confetti(e.clientX, e.clientY, 18);
    }
    const startBubbles = () => { if (!bubTimer) { spawn(); bubTimer = setInterval(spawn, 600); } };
    const stopBubbles = () => { clearInterval(bubTimer); bubTimer = null; };
    return {
      show() {
        if (!card) build();
        card.classList.add('on'); last = 0; if (!raf) raf = requestAnimationFrame(loop);
        const tip = () => { tipEl.innerHTML = factHTML(nextTip(), true); };
        facts.hide(); tip(); clearInterval(tipTimer); tipTimer = setInterval(tip, 7000); // one fact at a time on screen
        if (!card.querySelector('[data-toy=pop]').hidden) startBubbles();
      },
      hide() { if (card) card.classList.remove('on'); clearInterval(tipTimer); stopBubbles(); },
      busy: () => !!card && card.classList.contains('on') && (dragging || Math.abs(vel) > 1),
    };
  })();

  /* ---------- "working on it" pill ---------- */
  function busy(d) {
    busyN = Math.max(0, busyN + d);
    if (!pill) { pill = document.createElement('div'); pill.id = 'busy'; pill.setAttribute('role', 'status'); pill.innerHTML = '<span class="pen">✏️</span> Working on it<span class="dots"><i></i><i></i><i></i></span>'; document.body.appendChild(pill); }
    pill.classList.toggle('on', busyN > 0);
    clearTimeout(showTimer); clearTimeout(hideTimer);
    if (busyN > 0) { if (!reduced) showTimer = setTimeout(() => toys.show(), 700); } // quick answers never flash a toy
    else {
      const tryHide = () => (toys.busy() ? (hideTimer = setTimeout(tryHide, 600)) : toys.hide()); // let a spin finish
      hideTimer = setTimeout(tryHide, 500);
    }
  }

  /* ---------- page-flip: layered curtains rise when you move between our pages ---------- */
  const sheet = document.createElement('div'); sheet.id = 'flip'; sheet.setAttribute('aria-hidden', 'true');
  // two curtains (sand, then dotted burgundy) rise on a soft curve; the word slides in letter by letter,
  // a marigold squiggle draws itself underneath and a small line says where you are going
  const PAGE_NAMES = { '': 'Home', 'index.html': 'Home', 'characters.html': 'My Characters', 'templates.html': 'Templates', 'creator.html': 'The Creator' };
  const pageName = (path) => PAGE_NAMES[path.split('/').pop()] || 'Doodlio';
  sheet.innerHTML = '<i class="fl fl1"></i><i class="fl fl2"></i><div class="fc">' +
    '<svg class="pen" viewBox="0 0 64 64" aria-hidden="true"><g transform="rotate(38 32 32)" stroke="#3A3D3A" stroke-width="2.6" stroke-linejoin="round">' +
    '<rect x="24" y="5" width="16" height="36" rx="4" fill="#E3A63B"/><path d="M24 13h16" fill="none"/><rect x="24" y="5" width="16" height="8" rx="4" fill="#DAC2B2"/>' +
    '<path d="M24 41h16l-8 15z" fill="#F7F2E0"/><path d="M29.6 50.5h4.8L32 56z" fill="#3A3D3A"/><path d="M32 17v20" stroke="#F7F2E0" stroke-opacity=".55" stroke-width="2" stroke-linecap="round"/></g></svg>' +
    '<b class="word">' + 'Doodlio'.split('').map((c, i) => `<span class="ch" style="--i:${i}">${c}</span>`).join('') + '</b>' +
    '<svg class="sq" viewBox="0 0 180 26" aria-hidden="true"><path pathLength="1" d="M5 15C22 3 36 25 54 14S86 3 104 14 138 25 175 11"/></svg>' +
    '<small class="to"></small></div>';
  document.body.appendChild(sheet);
  const toLabel = sheet.querySelector('.to');
  try {
    if (sessionStorage.getItem('doodlio.flip') && !reduced) { // we just arrived from another page of ours: uncover it
      sessionStorage.removeItem('doodlio.flip'); toLabel.textContent = pageName(location.pathname); sheet.classList.add('cover');
      requestAnimationFrame(() => requestAnimationFrame(() => { sheet.classList.remove('cover'); sheet.classList.add('leave'); }));
      setTimeout(() => sheet.classList.remove('leave'), 800);
    }
  } catch { /* storage blocked: no wipe, nothing lost */ }
  // warm up the next page as soon as a pointer heads for a link, so it is ready when the curtain is up
  const warmed = new Set();
  const warm = (e) => {
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a) return;
    const u = new URL(a.href, location.href);
    if (u.origin !== location.origin || u.pathname === location.pathname || warmed.has(u.pathname)) return;
    warmed.add(u.pathname);
    const l = document.createElement('link'); l.rel = 'prefetch'; l.href = u.pathname; document.head.appendChild(l);
  };
  ['pointerover', 'focusin', 'touchstart'].forEach((t) => document.addEventListener(t, warm, { passive: true }));
  addEventListener('pageshow', (e) => { if (e.persisted) sheet.classList.remove('in', 'cover', 'leave'); });
  let navTimer = null;
  function flipTo(url) {
    if (reduced) { location.href = url; return; }
    try { sessionStorage.setItem('doodlio.flip', '1'); } catch { /* fine */ }
    toLabel.textContent = pageName(new URL(url, location.href).pathname);
    sheet.classList.remove('leave'); sheet.classList.add('in');
    clearTimeout(navTimer); navTimer = setTimeout(() => { location.href = url; }, 470); // the moment the screen is covered
  }

  /* ---------- secret: press the logo five times ---------- */
  let logoClicks = 0, logoTimer = null;
  function secret() {
    mascot.cheer('You found the secret! Doodlio loves you 💛');
    const mark = document.querySelector('.brand .mark'); if (mark) { mark.classList.add('spin'); setTimeout(() => mark.classList.remove('spin'), 1400); }
    if (reduced) return;
    for (let i = 0; i < 6; i++) setTimeout(() => confetti(innerWidth * (0.12 + Math.random() * 0.76), innerHeight * (0.2 + Math.random() * 0.4), 30), i * 260);
    for (let i = 0; i < 26; i++) {
      const r = document.createElement('i'); r.className = 'rain'; r.textContent = ['✏️', '🎨', '⭐', '🖍️', '💛'][i % 5];
      r.style.cssText = `left:${Math.random() * 100}vw;animation-delay:${Math.random() * 1.6}s;font-size:${22 + Math.random() * 22}px`;
      document.body.appendChild(r); r.addEventListener('animationend', () => r.remove());
    }
  }

  /* one click handler for every internal link: the secret, then the page flip */
  document.addEventListener('click', (e) => {
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target || a.hasAttribute('download')) return;
    const u = new URL(a.href, location.href);
    if (u.origin !== location.origin) return;
    const home = (p) => p.replace(/\/index\.html$/, '/'); // "/" and "/index.html" are the same page
    const same = home(u.pathname) === home(location.pathname) && u.search === location.search;
    if (same && (u.hash || u.href === location.href)) { if (!a.classList.contains('brand')) return; }
    if (a.classList.contains('brand')) { // five quick presses = the secret; one press still goes home
      e.preventDefault(); logoClicks++; clearTimeout(logoTimer); clearTimeout(navTimer);
      if (logoClicks >= 5) { logoClicks = 0; secret(); return; }
      logoTimer = setTimeout(() => { logoClicks = 0; if (!same) flipTo(u.href); }, 600);
      return;
    }
    e.preventDefault(); flipTo(u.href);
  });

  /* ---------- sparkle trail behind the mouse (switch it off with the wand button) ---------- */
  let trailOn = store.get('doodlio.trail', matchMedia('(pointer: fine)').matches && !reduced);
  const trailBtn = document.getElementById('trail');
  const paintTrail = () => { if (trailBtn) { trailBtn.setAttribute('aria-pressed', String(trailOn)); trailBtn.classList.toggle('off', !trailOn); } };
  paintTrail();
  if (trailBtn) trailBtn.addEventListener('click', () => { trailOn = !trailOn; store.set('doodlio.trail', trailOn); paintTrail(); });
  let lastSpark = 0;
  addEventListener('pointermove', (e) => {
    if (!trailOn || reduced || e.pointerType === 'touch') return;
    const now = performance.now(); if (now - lastSpark < 45 || $$('.spk').length > 36) return; lastSpark = now;
    const s = document.createElement('i'); s.className = 'spk'; s.textContent = '✦';
    s.style.cssText = `left:${e.clientX}px;top:${e.clientY}px;color:${COLORS[Math.floor(Math.random() * COLORS.length)]};font-size:${10 + Math.random() * 12}px;--dx:${Math.random() * 30 - 15}px`;
    document.body.appendChild(s); s.addEventListener('animationend', () => s.remove());
  }, { passive: true });

  window.Doodlio = { confetti, busy, store, chars, mascot, reduced, fact: facts.show, speak };
})();
