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

  /* ---------- "working on it" pill ---------- */
  let busyN = 0, pill = null;
  function busy(d) {
    busyN = Math.max(0, busyN + d);
    if (!pill) { pill = document.createElement('div'); pill.id = 'busy'; pill.setAttribute('role', 'status'); pill.innerHTML = '<span class="pen">✏️</span> Working on it<span class="dots"><i></i><i></i><i></i></span>'; document.body.appendChild(pill); }
    pill.classList.toggle('on', busyN > 0);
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
