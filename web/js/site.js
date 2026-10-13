/* Shared bits for every Doodlio page: nav, footer, small animations, loading toys and the "My Characters" store. */
(() => {
  const PAGES = [
    ['index.html', '🏠', 'Home'], ['characters.html', '✏️', 'My Characters'], ['templates.html', '🎨', 'Templates'],
  ];
  const here = location.pathname.split('/').pop() || 'index.html';
  const COLORS = ['#f26b57', '#f8c734', '#7bd9ae', '#6db6ee', '#9b8de0', '#f5a23a'];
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

  /* ---------- "did you know?" tips, shown while the server works (and when you poke the mascot) ---------- */
  const TIPS = [
    'Doodlio looks for 16 joints in your drawing: head, neck, shoulders, elbows, hands, hips, knees and feet.',
    'Animators call a skeleton like this a “rig”. Yours was found without you doing any rigging!',
    'Your elbow bends like a door hinge, but your shoulder swings round in a circle.',
    'Grown-ups have 206 bones. Babies are born with around 300 that slowly join together.',
    'A mesh is a net of tiny triangles stretched over your drawing so it can bend.',
    'Movies show about 24 pictures every second. Fast changes look like smooth movement.',
    'Dark lines on plain paper are the easiest for Doodlio to read.',
    'Wrong dot? Drag it. You are the boss of the skeleton.',
    'Stick figures are great characters: simple drawings are the easiest to move.',
    'A joint is where two bones meet. Knees, elbows and knuckles are all joints!',
    'Every drawing is different: wobbly lines and odd proportions are welcome here.',
  ];
  let tipAt = Math.floor(Math.random() * TIPS.length);
  const nextTip = () => TIPS[(tipAt = (tipAt + 1) % TIPS.length)];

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
    pal.querySelector('.face').addEventListener('click', () => api.say(nextTip(), 'happy', 7000));
    if (!sessionStorage.getItem('doodlio.hello')) { try { sessionStorage.setItem('doodlio.hello', '1'); } catch { /* fine */ } setTimeout(() => api.say('Hi! I’m Doodle. Press me for a fun fact.'), 900); }
    return api;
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
          <g id="fsp"><g stroke="#2b211c" stroke-width="3.5" stroke-linejoin="round">
            <path d="M0 0 L0 -34" stroke-width="22" stroke-linecap="round"/><path d="M0 0 L29.4 17" stroke-width="22" stroke-linecap="round"/><path d="M0 0 L-29.4 17" stroke-width="22" stroke-linecap="round"/>
            <path d="M0 0 L0 -34" stroke-width="16" stroke-linecap="round" stroke="#f26b57"/><path d="M0 0 L29.4 17" stroke-width="16" stroke-linecap="round" stroke="#f8c734"/><path d="M0 0 L-29.4 17" stroke-width="16" stroke-linecap="round" stroke="#7bd9ae"/>
            <circle r="13" fill="#fffdf6"/><circle r="5" fill="#6db6ee"/>
            <circle cx="0" cy="-34" r="5" fill="#fffdf6"/><circle cx="29.4" cy="17" r="5" fill="#fffdf6"/><circle cx="-29.4" cy="17" r="5" fill="#fffdf6"/>
          </g></g></svg><small class="cnt">Spins: 0 · drag, flick or press Space</small></div>
        <div class="toy" data-toy="pop" hidden><div class="sea" aria-label="Bubbles. Pop them!"></div><small class="cnt2">Popped: 0 · tap the bubbles</small></div>
        <p class="tip"><b>Did you know?</b> <span></span></p>`;
      document.body.appendChild(card);
      svg = card.querySelector('svg'); rot = card.querySelector('#fsp'); count = card.querySelector('.cnt');
      sea = card.querySelector('.sea'); popCount = card.querySelector('.cnt2'); tipEl = card.querySelector('.tip span');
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
        tipEl.textContent = nextTip(); clearInterval(tipTimer); tipTimer = setInterval(() => { tipEl.textContent = nextTip(); }, 6000);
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

  /* ---------- page-flip: a coral sheet wipes across when you move between our pages ---------- */
  const sheet = document.createElement('div'); sheet.id = 'flip'; sheet.setAttribute('aria-hidden', 'true');
  sheet.innerHTML = '<div class="pencil">✏️</div><b>Doodlio</b>';
  document.body.appendChild(sheet);
  try {
    if (sessionStorage.getItem('doodlio.flip') && !reduced) { // we just arrived from another page of ours: uncover it
      sessionStorage.removeItem('doodlio.flip'); sheet.classList.add('cover');
      requestAnimationFrame(() => requestAnimationFrame(() => { sheet.classList.remove('cover'); sheet.classList.add('leave'); }));
      setTimeout(() => sheet.classList.remove('leave'), 700);
    }
  } catch { /* storage blocked: no wipe, nothing lost */ }
  addEventListener('pageshow', (e) => { if (e.persisted) sheet.classList.remove('in', 'cover', 'leave'); });
  let navTimer = null;
  function flipTo(url) {
    if (reduced) { location.href = url; return; }
    try { sessionStorage.setItem('doodlio.flip', '1'); } catch { /* fine */ }
    sheet.classList.add('in');
    clearTimeout(navTimer); navTimer = setTimeout(() => { location.href = url; }, 260);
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
    const same = u.pathname === location.pathname && u.search === location.search;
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

  window.Doodlio = { confetti, busy, store, chars, mascot, reduced };
})();
