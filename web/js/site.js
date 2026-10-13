/* Shared bits for every Doodlio page: nav, footer, small animations and the "My Characters" store. */
(() => {
  const PAGES = [
    ['index.html', '🏠', 'Home'], ['characters.html', '✏️', 'My Characters'], ['templates.html', '🎨', 'Templates'],
  ];
  const here = location.pathname.split('/').pop() || 'index.html';
  const COLORS = ['#f26b57', '#f8c734', '#7bd9ae', '#6db6ee', '#9b8de0', '#f5a23a'];
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- nav + footer ---------- */
  const nav = document.getElementById('nav');
  if (nav) {
    nav.innerHTML = `<div class="wrap navin">
      <a class="brand" href="index.html" aria-label="Doodlio home"><span class="mark">✏️</span><b>Doodlio</b></a>
      <div class="links">${PAGES.map(([h, e, t]) => `<a href="${h}"${h === here ? ' class="on" aria-current="page"' : ''}><span aria-hidden="true">${e}</span> ${t}</a>`).join('')}</div>
      <div class="right"><a class="btn yellow demo" href="creator.html?demo=1" data-pop>✨ Demo</a><a class="help" href="index.html#how" aria-label="How it works">?</a></div>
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
  document.querySelectorAll('.rev').forEach((el, i) => { el.style.transitionDelay = (i % 4) * 80 + 'ms'; io.observe(el); });

  if (!reduced) {
    document.querySelectorAll('[data-tilt]').forEach((el) => {
      el.addEventListener('pointermove', (e) => {
        const r = el.getBoundingClientRect();
        el.style.setProperty('--rx', ((e.clientX - r.left) / r.width - 0.5) * 10 + 'deg');
        el.style.setProperty('--ry', (0.5 - (e.clientY - r.top) / r.height) * 10 + 'deg');
      });
      el.addEventListener('pointerleave', () => { el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg'); });
    });
    addEventListener('pointermove', (e) => document.querySelectorAll('.mascot').forEach((m) => {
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

  /* ---------- "working on it" pill + a fidget spinner for anything that takes a while ---------- */
  let busyN = 0, pill = null, showTimer = null, hideTimer = null;
  const spinner = (() => {
    let card = null, svg = null, angle = 0, vel = 0, total = 0, raf = 0, last = 0, spins = 0, dragging = null, count = null;
    const build = () => {
      card = document.createElement('div'); card.id = 'fidget';
      card.innerHTML = `<b>Spin me while you wait!</b><small>Drag, flick or press Space</small>
        <svg viewBox="-60 -60 120 120" tabindex="0" role="img" aria-label="Fidget spinner. Drag to spin it.">
          <g id="fsp"><g stroke="#2b211c" stroke-width="3.5" stroke-linejoin="round">
            <path d="M0 0 L0 -34" stroke-width="22" stroke-linecap="round" stroke="#2b211c"/>
            <path d="M0 0 L29.4 17" stroke-width="22" stroke-linecap="round" stroke="#2b211c"/>
            <path d="M0 0 L-29.4 17" stroke-width="22" stroke-linecap="round" stroke="#2b211c"/>
            <path d="M0 0 L0 -34" stroke-width="16" stroke-linecap="round" stroke="#f26b57"/>
            <path d="M0 0 L29.4 17" stroke-width="16" stroke-linecap="round" stroke="#f8c734"/>
            <path d="M0 0 L-29.4 17" stroke-width="16" stroke-linecap="round" stroke="#7bd9ae"/>
            <circle r="13" fill="#fffdf6"/><circle r="5" fill="#6db6ee"/>
            <circle cx="0" cy="-34" r="5" fill="#fffdf6"/><circle cx="29.4" cy="17" r="5" fill="#fffdf6"/><circle cx="-29.4" cy="17" r="5" fill="#fffdf6"/>
          </g></g></svg><small class="cnt">Spins: 0</small>`;
      document.body.appendChild(card); svg = card.querySelector('svg'); count = card.querySelector('.cnt');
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
    };
    function turn(d) {
      angle += d; total += Math.abs(d);
      const n = Math.floor(total / 360);
      if (n > spins) { spins = n; count.textContent = 'Spins: ' + spins; if (spins % 10 === 0) { const r = svg.getBoundingClientRect(); confetti(r.left + r.width / 2, r.top, 18); } }
      card.querySelector('#fsp').setAttribute('transform', `rotate(${angle})`);
    }
    function loop(now) {
      const dt = Math.min(48, now - (last || now)) / 16; last = now;
      if (!dragging && Math.abs(vel) > 0.02) { turn(vel * dt); vel *= Math.pow(0.985, dt); }
      raf = card.classList.contains('on') ? requestAnimationFrame(loop) : 0;
    }
    return {
      show() { if (!card) build(); card.classList.add('on'); last = 0; if (!raf) raf = requestAnimationFrame(loop); },
      hide() { if (card) card.classList.remove('on'); },
      busy: () => !!card && card.classList.contains('on') && (dragging || Math.abs(vel) > 1),
    };
  })();
  function busy(d) {
    busyN = Math.max(0, busyN + d);
    if (!pill) { pill = document.createElement('div'); pill.id = 'busy'; pill.setAttribute('role', 'status'); pill.innerHTML = '<span class="pen">✏️</span> Working on it<span class="dots"><i></i><i></i><i></i></span>'; document.body.appendChild(pill); }
    pill.classList.toggle('on', busyN > 0);
    clearTimeout(showTimer); clearTimeout(hideTimer);
    if (busyN > 0) { if (!reduced) showTimer = setTimeout(() => spinner.show(), 700); } // quick answers never flash a toy
    else {
      const tryHide = () => (spinner.busy() ? (hideTimer = setTimeout(tryHide, 600)) : spinner.hide()); // let a spin finish
      hideTimer = setTimeout(tryHide, 500);
    }
  }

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

  window.Doodlio = { confetti, busy, store, chars, reduced };
})();
