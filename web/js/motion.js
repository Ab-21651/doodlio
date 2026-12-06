/* Doodlio motion: smooth scrolling (Lenis) and scroll-linked reveals (GSAP, ScrollTrigger, SplitText).
   It only moves what is already on the page: no layout, copy or structure changes. If the libraries did
   not load (offline) or the visitor prefers reduced motion, it does nothing and the page stays as it was.

   GSAP animates CSS variables (--mx, --my, --py, --ms, --mr) that feed the individual translate / scale /
   rotate properties (see "motion" in style.css), so it never fights the existing hover transforms, the
   float/bob keyframes or the 3D tilt on the hero screens. */
(() => {
  const root = document.documentElement;
  const ready = () => root.classList.remove('mp');
  const { gsap, ScrollTrigger, SplitText, Lenis } = window;
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || !gsap || !ScrollTrigger) { ready(); return; }
  gsap.registerPlugin(ScrollTrigger);
  if (SplitText) gsap.registerPlugin(SplitText);
  root.classList.add('motion');

  const $ = (s, el = document) => el.querySelector(s);
  const all = (s, el = document) => gsap.utils.toArray(typeof s === 'string' ? el.querySelectorAll(s) : s);
  const M = (s, el) => { const a = all(s, el); a.forEach((e) => e.classList.add('m')); return a; };
  const EASE = 'expo.out';
  const replay = 'play none none reverse'; // in on the way down, back out on the way up
  const PAL = { pearl: '#F7F2E0', sand: '#E9DCCB', olive: '#D8DACB', berry: '#8E3B46' }; // section colours: pearl and palette tints

  // site.js staggers .rev with a transition-delay for its plain reveal; motion.js reveals them itself
  all('.rev').forEach((e) => { e.classList.add('in'); e.style.transitionDelay = ''; });

  /* ---------- smooth scrolling ---------- */
  let lenis = null;
  if (Lenis) {
    lenis = new Lenis({ lerp: 0.085, wheelMultiplier: 0.9, smoothWheel: true });
    lenis.on('scroll', ScrollTrigger.update);
    gsap.ticker.add((t) => lenis.raf(t * 1000));
    gsap.ticker.lagSmoothing(0);
    if (window.Doodlio) window.Doodlio.lenis = lenis;
  }
  const nav = $('#nav');
  // links to a section on this page ("How it works", "?") glide there instead of jumping
  document.addEventListener('click', (e) => {
    const a = e.target.closest && e.target.closest('a[href*="#"]');
    if (!a || !lenis || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const u = new URL(a.href, location.href);
    const home = (p) => p.replace(/\/index\.html$/, '/');
    if (home(u.pathname) !== home(location.pathname) || u.search !== location.search || !u.hash) return;
    const target = u.hash === '#top' ? 0 : document.getElementById(decodeURIComponent(u.hash.slice(1)));
    if (target === null) return;
    e.preventDefault();
    lenis.scrollTo(target, { offset: -((nav && nav.offsetHeight) || 0) - 14, duration: 1.5 });
    history.replaceState(null, '', u.hash);
  });

  /* ---------- nav: a thin marigold line shows how far down the page you are ---------- */
  if (nav) {
    ScrollTrigger.create({
      start: 0, end: 'max',
      onUpdate: (s) => { nav.style.setProperty('--progress', s.progress.toFixed(4)); nav.classList.toggle('scrolled', s.scroll() > 8); },
    });
  }

  /* ---------- helpers ---------- */
  // words rise out of a clipped line, one after another
  function words(el, vars = {}) {
    if (!el || !el.textContent.replace(/ /g, '').trim()) return null;
    if (!SplitText) return gsap.fromTo(M(el), { '--my': '28px', opacity: 0 }, { '--my': '0px', opacity: 1, duration: 1, ease: EASE, ...vars });
    const s = SplitText.create(el, { type: 'words', mask: 'words', wordsClass: 'dw', ignore: 'svg' });
    return gsap.fromTo(s.words, { yPercent: 115 }, { yPercent: 0, duration: 1.1, ease: EASE, stagger: 0.06, ...vars });
  }
  const onScroll = (trigger, start = 'top 84%') => ({ scrollTrigger: { trigger, start, toggleActions: replay } });

  /* ---------- home: hero intro on load, then it eases away as you scroll ---------- */
  function hero() {
    const h = $('.hero');
    if (!h) return;
    const copy = $('.wrap > div:first-child', h), duo = $('.duo', h);
    const floaters = M('.chip, .mascot, .retarget', h);
    const tl = gsap.timeline({ defaults: { ease: EASE, duration: 1.1 }, delay: 0.1 });
    tl.fromTo(M('.tag', h), { '--my': '18px', opacity: 0 }, { '--my': '0px', opacity: 1, duration: 0.8 });
    const h1 = words($('h1', h), { stagger: 0.09, duration: 1.25 });
    if (h1) tl.add(h1, 0.12);
    tl.fromTo(M('p.sub', h), { '--my': '24px', opacity: 0 }, { '--my': '0px', opacity: 1 }, 0.45)
      .fromTo(M('.cta .btn', h), { '--my': '22px', opacity: 0 }, { '--my': '0px', opacity: 1, stagger: 0.1 }, 0.6)
      .fromTo(M('.wrap > div:first-child > .fine, .proof', h), { '--my': '16px', opacity: 0 }, { '--my': '0px', opacity: 1, stagger: 0.08 }, 0.75)
      .fromTo(M(duo), { '--my': '46px', '--ms': 0.95, opacity: 0 }, { '--my': '0px', '--ms': 1, opacity: 1, duration: 1.5 }, 0.2)
      .fromTo(M('.screen', duo), { '--my': '30px', '--mr': (i) => (i ? '3deg' : '-3deg') }, { '--my': '0px', '--mr': '0deg', duration: 1.4, stagger: 0.14 }, 0.3)
      .fromTo(M('.link', duo), { opacity: 0, '--ms': 0.6 }, { opacity: 1, '--ms': 1, duration: 0.8 }, 0.9)
      .fromTo(floaters, { '--ms': 0.4, opacity: 0 }, { '--ms': 1, opacity: 1, ease: 'back.out(2)', duration: 0.8, stagger: 0.1 }, 0.95);
    ready();

    // scroll away: the words drift up and soften, the stage lags behind, the chips float off at their own pace
    const away = { trigger: h, start: 'top top', end: 'bottom top', scrub: 1 };
    M(copy);
    gsap.timeline({ scrollTrigger: away })
      .to(copy, { '--py': '-90px', opacity: 0.2, ease: 'none' }, 0)
      .to(duo, { '--py': '-150px', ease: 'none' }, 0);
    const speeds = { mascot: -230, retarget: -90 };
    floaters.forEach((f, i) => {
      const k = f.classList.contains('mascot') ? 'mascot' : f.classList.contains('retarget') ? 'retarget' : null;
      gsap.to(f, { '--py': (k ? speeds[k] : -120 - i * 55) + 'px', ease: 'none', scrollTrigger: away });
    });
  }

  /* ---------- the page colour eases from section to section ---------- */
  function pageColour() {
    const plan = [['.hero', PAL.pearl], ['#how', PAL.pearl], ['.diff', PAL.sand], ['#who', PAL.pearl], ['.hood', PAL.olive], ['.safe', PAL.pearl]];
    const set = (c) => gsap.to(root, { '--page': c, duration: 0.9, ease: 'power2.out', overwrite: 'auto' });
    gsap.set(root, { '--page': PAL.pearl });
    plan.forEach(([sel, c]) => {
      const el = $(sel);
      if (el) ScrollTrigger.create({ trigger: el, start: 'top 55%', end: 'bottom 55%', onToggle: (s) => s.isActive && set(c) });
    });
  }

  /* ---------- section headings and leads ---------- */
  function headings() {
    all('section h2').forEach((h) => { if (!h.closest('.final')) words(h, onScroll(h, 'top 86%')); });
    all('section .lead').forEach((p) => words(p, { stagger: 0.012, duration: 0.9, delay: 0.15, ...onScroll(p, 'top 88%') }));
  }

  /* ---------- How it works: the four steps rise in, tilted, and settle; their numbers pop ---------- */
  function steps() {
    const box = $('.steps');
    if (!box) return;
    const st = M('.step', box);
    gsap.fromTo(st, { '--my': '80px', '--mr': (i) => (i % 2 ? '3deg' : '-3deg'), opacity: 0 },
      { '--my': '0px', '--mr': '0deg', opacity: 1, duration: 1.2, ease: EASE, stagger: 0.12, ...onScroll(box) });
    gsap.fromTo(M('.n', box), { '--ms': 0, '--mr': '-90deg' },
      { '--ms': 1, '--mr': '0deg', duration: 0.8, ease: 'back.out(2.2)', stagger: 0.12, delay: 0.35, ...onScroll(box) });
  }

  /* ---------- card rows: rise in, emoji pops, then a gentle parallax while you scroll past ---------- */
  function cards() {
    all('.cards').forEach((row) => {
      const cs = M('.card', row);
      gsap.fromTo(cs, { '--my': '70px', '--ms': 0.96, opacity: 0 },
        { '--my': '0px', '--ms': 1, opacity: 1, duration: 1.2, ease: EASE, stagger: 0.12, ...onScroll(row) });
      gsap.fromTo(M('.emoji', row), { '--ms': 0.2, '--mr': '-25deg' },
        { '--ms': 1, '--mr': '0deg', duration: 0.9, ease: 'back.out(2.4)', stagger: 0.12, delay: 0.3, ...onScroll(row) });
      if (matchMedia('(min-width: 760px)').matches) {
        cs.forEach((c, i) => gsap.fromTo(c, { '--py': (i === 1 ? 46 : 18) + 'px' }, {
          '--py': (i === 1 ? -46 : -18) + 'px', ease: 'none',
          scrollTrigger: { trigger: row, start: 'top bottom', end: 'bottom top', scrub: 1.2 },
        }));
      }
    });
  }

  /* ---------- Under the hood: the pipeline builds itself step by step, tied to the scroll ---------- */
  function pipeline() {
    const p = $('.pipeline');
    if (!p) return;
    gsap.fromTo(M(p.children), { '--my': '22px', '--ms': 0.85, opacity: 0 }, {
      '--my': '0px', '--ms': 1, opacity: 1, ease: 'power2.out', stagger: 0.18,
      scrollTrigger: { trigger: p, start: 'top 92%', end: 'top 50%', scrub: 1 },
    });
  }

  /* ---------- Safety: the box settles in, then each promise slides in ---------- */
  function safety() {
    const box = $('.safe .box');
    if (!box) return;
    gsap.fromTo(M(box), { '--my': '60px', '--ms': 0.97, opacity: 0 }, { '--my': '0px', '--ms': 1, opacity: 1, duration: 1.2, ease: EASE, ...onScroll(box) });
    gsap.fromTo(M('li', box), { '--mx': '-26px', opacity: 0 }, { '--mx': '0px', opacity: 1, duration: 0.9, ease: EASE, stagger: 0.12, delay: 0.25, ...onScroll(box) });
  }

  /* ---------- the last section: letters wave in, the button pops, the block grows to full size ---------- */
  function finale() {
    const f = $('.final');
    if (!f) return;
    const h = $('h2', f), btn = $('.btn', f), wrap = $('.wrap', f);
    if (SplitText && h) {
      const s = SplitText.create(h, { type: 'words,chars', charsClass: 'dc' });
      gsap.fromTo(s.chars, { yPercent: 70, rotate: 10, opacity: 0 }, { yPercent: 0, rotate: 0, opacity: 1, duration: 0.9, ease: 'back.out(1.8)', stagger: 0.022, ...onScroll(f, 'top 72%') });
    }
    if (btn) gsap.fromTo(M(btn), { '--ms': 0.6, opacity: 0 }, { '--ms': 1, opacity: 1, duration: 0.9, ease: 'back.out(2.4)', delay: 0.45, ...onScroll(f, 'top 72%') });
    // the burgundy panel opens out from a rounded card to the full width as it arrives
    gsap.fromTo(f, { clipPath: 'inset(0% 5% 0% 5% round 56px 56px 0px 0px)' }, { clipPath: 'inset(0% 0% 0% 0% round 0px 0px 0px 0px)', ease: 'none', scrollTrigger: { trigger: f, start: 'top bottom', end: 'top 30%', scrub: 1 } });
    gsap.fromTo(M(wrap), { '--py': '70px' }, { '--py': '0px', ease: 'none', scrollTrigger: { trigger: f, start: 'top bottom', end: 'top 35%', scrub: 1 } });
  }

  /* ---------- My Characters / Templates: the title rises, tiles arrive in a soft stagger ---------- */
  function innerPage() {
    const top = $('.page .top');
    if (!top) return;
    const t = gsap.timeline({ defaults: { ease: EASE } });
    const h1 = words($('h1', top), { stagger: 0.07 });
    if (h1) t.add(h1, 0);
    t.fromTo(M(top.querySelectorAll('p, .btn')), { '--my': '20px', opacity: 0 }, { '--my': '0px', opacity: 1, duration: 0.9, stagger: 0.08 }, 0.25);
    const seen = new WeakSet();
    const reveal = () => {
      const fresh = all('.grid > *, .empty').filter((e) => !seen.has(e));
      if (!fresh.length) return;
      fresh.forEach((e) => seen.add(e));
      ScrollTrigger.batch(M(fresh), {
        start: 'top 92%',
        onEnter: (b) => gsap.fromTo(b, { '--my': '50px', '--ms': 0.95, opacity: 0 }, { '--my': '0px', '--ms': 1, opacity: 1, duration: 1, ease: EASE, stagger: 0.07, overwrite: true }),
      });
      ScrollTrigger.refresh();
    };
    reveal();
    // tiles are drawn by the page's own script, sometimes after a fetch: animate them as they appear
    new MutationObserver(reveal).observe($('.page') || document.body, { childList: true, subtree: true });
  }

  /* ---------- start once the fonts are in, so the text splits where it really wraps ---------- */
  const fonts = document.fonts ? document.fonts.ready : Promise.resolve();
  Promise.race([fonts, new Promise((r) => setTimeout(r, 1200))]).then(() => {
    hero();
    pageColour();
    headings();
    steps();
    cards();
    pipeline();
    safety();
    finale();
    innerPage();
    ready();
    ScrollTrigger.refresh();
    addEventListener('load', () => ScrollTrigger.refresh());
  });
})();
