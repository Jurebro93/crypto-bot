// tests/test_ekran_offline: the new first screen, rendered. Every state (an HTML file) at four widths, once more without scripts: how many words stand on the first
// screen, how many sizes of letters, what is smaller than a finger, the weakest contrast, boxes in boxes, names that cover each other or a dot, lines through a name
// or through somebody else's dot, what sticks out. On the first file also what a finger opens on Bitcoin's dot and on the names.
//   node tests/ekran_playwright.js <file.html> ...
//   node tests/ekran_playwright.js red <file.html#...> ...     the row of views on a phone: is it one line, is the open view in sight, the title and the line under it
//   node tests/ekran_playwright.js dio <selector> <file.html> ...     the same limits on one part of an older page, with its boxes open
const { chromium } = require('playwright');

const mjeri = sel => {
  const vidi = e => e.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().width > 0 && !e.closest('[style*="clip-path"]');
  const traka = document.querySelector('.bbar'), dno = getComputedStyle(traka).display === 'none' ? innerHeight : traka.getBoundingClientRect().top;
  const boja = s => (s.match(/[\d.]+/g) || []).map(Number), lin = v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
  const L = x => .2126 * lin(x[0]) + .7152 * lin(x[1]) + .0722 * lin(x[2]);
  const pozadina = e => { for (; e; e = e.parentElement) { const q = boja(getComputedStyle(e).backgroundColor); if (q.length && (q[3] === undefined || q[3] > .5)) return q } return [255, 255, 255] };
  const moj = e => !sel || e.closest(sel);
  const velicine = {}, w = document.createTreeWalker(document.body, 4); let q, prvi = 0, kontrast = 99, rijeci = 0;
  while ((q = w.nextNode())) {
    const p = q.parentElement;
    if (!q.data.trim() || p.closest('script,style,title') || !vidi(p) || !moj(p)) continue;
    rijeci += q.data.trim().split(/\s+/).length;
    const s = getComputedStyle(p), a = L(boja(p.closest('svg') ? s.fill : s.color)), b = L(pozadina(p));
    velicine[s.fontSize] = 1; kontrast = Math.min(kontrast, (Math.max(a, b) + .05) / (Math.min(a, b) + .05));
    if (p.getBoundingClientRect().top < dno || p.closest('.bbar')) prvi += q.data.trim().split(/\s+/).length;
  }
  const okvir = e => { const s = getComputedStyle(e); return parseFloat(s.borderTopWidth) > 0 && parseFloat(s.borderLeftWidth) > 0 || boja(s.backgroundColor)[3] !== 0 && s.backgroundColor !== getComputedStyle(document.body).backgroundColor };
  const iznad = e => { const x = []; for (e = e.parentElement; e && e.tagName !== 'MAIN'; e = e.parentElement) x.push(e); return x };
  const natpisi = [...document.querySelectorAll('.ds-t text,.ds-g b,.ds-g span,.ds-x span,.ds-x b,.zns svg text')].filter(vidi).map(e => [e.textContent, e.getBoundingClientRect()]), sudari = [];
  natpisi.forEach(([a, r], i) => { if (r.left < -1 || r.right > innerWidth + 1) sudari.push(a); natpisi.slice(i + 1).forEach(([b, t]) => { if (r.left < t.right - 1 && t.left < r.right - 1 && r.top < t.bottom - 3 && t.top < r.bottom - 3) sudari.push(a + ' x ' + b) }) });
  const prvo = document.querySelector('.ds-g b'), prsten = document.querySelector('.ds-g .ds-o');                          // the ring has a name under the axis: no other number stands at it
  if (prvo && prsten) { const a = prvo.getBoundingClientRect(), c = prsten.getBoundingClientRect();
    if (c.left < a.right + 3 && a.left < c.right + 3 && Math.max(c.top - a.bottom, a.top - c.bottom) < 12) sudari.push(prvo.textContent + ' uz prsten') }
  const crte = [], T = [...document.querySelectorAll('.ds-t text')].map(e => [e.textContent, e.getBoundingClientRect()]), C = [...document.querySelectorAll('.ds-t circle')].map(e => [e.textContent, e.getBoundingClientRect()]);
  for (const [a, r] of T) for (const [b, c] of C) if (r.left < c.right - 1.5 && c.left < r.right - 1.5 && r.top + 3 < c.bottom - 1.5 && c.top < r.bottom - 4.5) crte.push(a + ' na ' + b);
  [...document.querySelectorAll('.ds-t line')].slice(1).map(e => e.getBoundingClientRect()).forEach((l, k) => {
    for (const [a, r] of T) if (l.left > r.left + 1 && l.left < r.right - 1 && l.top < r.bottom - 5 && l.bottom > r.top + 5) crte.push('crta ' + k + ' kroz ' + a);
    if (k) for (const [b, c] of C) if (!b.startsWith('Bitcoin') && Math.abs(l.left - (c.left + c.right) / 2) < 4.5 && l.top < c.top + 3 && l.bottom > c.bottom - 3) crte.push('crta ' + k + ' kroz ' + b) });
  return { sirina: innerWidth, crte, vuce: document.documentElement.scrollWidth, prvi, rijeci, velicine: Object.keys(velicine), kontrast, sudari,
    mali: [...document.querySelectorAll('a,button,summary,input')].filter(e => vidi(e) && moj(e) && !e.closest('svg') && e.getBoundingClientRect().height < 43.9).map(e => (e.innerText || e.id || e.className) + ' ' + e.getBoundingClientRect().height),
    van: [...document.querySelectorAll('main *')].filter(e => vidi(e) && moj(e) && !e.closest('svg,.ek-red') && (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1
      || !sel && getComputedStyle(e).overflowX !== 'visible' && e.scrollWidth > e.clientWidth + 1)).map(e => e.tagName + '.' + e.className + ' ' + e.scrollWidth + '/' + e.clientWidth),      // beyond the window, or cut inside of it (a wide table in its own frame)
    crtice: [...document.querySelectorAll('main *')].filter(e => vidi(e) && [...e.childNodes].some(q => q.nodeType === 3 && /\p{L}-\p{L}/u.test(q.data)) && getComputedStyle(e).fontVariantNumeric.includes('tabular')).map(e => e.textContent.slice(0, 40)),       // Inter: "SAD - u"
    okviri: [...document.querySelectorAll('.ds *')].filter(e => vidi(e) && e.getBoundingClientRect().height > 30 && okvir(e) && iznad(e).some(okvir)).map(e => e.className),
    tekst: [...document.querySelectorAll('.ds')].map(e => e.innerText).join('\n') };
};

// a finger drawn over the day's chart: by how many px the chart moves under it, what stands above it on the way, does everything come back
const prst = () => {
  const g = document.querySelector('.ds-g'), c = document.querySelector('.ds-c'); if (!g) return null;
  const q = g.getBoundingClientRect(), prije = c.innerText, tekst = []; let skok = 0;
  for (let k = 0; k <= 24; k++) {
    g.dispatchEvent(new PointerEvent('pointermove', { clientX: q.left + q.width * k / 24, clientY: q.top + 40 }));
    tekst.push(c.innerText.replace(/\s+/g, ' ')); skok = Math.max(skok, Math.abs(g.getBoundingClientRect().top - q.top));
  }
  g.dispatchEvent(new PointerEvent('pointerup'));
  return { skok, razlicitih: new Set(tekst).size, vraceno: c.innerText === prije };
};

// two paragraphs (not a date or a short line) of the same letters with hardly any air between them, one of them ours
const zalijepljeni = sel => {
  const o = [...document.querySelectorAll('main p,main small')].filter(e => e.checkVisibility() && e.innerText.trim()), odlomak = e => e.innerText.length > 60, slova = e => parseFloat(getComputedStyle(e).fontSize);
  return o.slice(1).filter((e, i) => { const a = o[i].getBoundingClientRect(), b = e.getBoundingClientRect();
    return (e.closest(sel) || o[i].closest(sel)) && odlomak(e) && odlomak(o[i]) && Math.abs(slova(e) - slova(o[i])) <= 1 && a.left < b.right && b.left < a.right && Math.abs(b.top - a.bottom) < 6 }).map(e => e.innerText.slice(0, 50));
};

const red = () => {
  const r = [...document.querySelectorAll('.ek-red')].filter(e => e.checkVisibility()), o = r[0].querySelector('.on'), q = o.getBoundingClientRect(), t = r[0].getBoundingClientRect();
  return { sirina: innerWidth, vuce: document.documentElement.scrollWidth, redova: r.length, visina: r[0].offsetHeight, otvoren: o.textContent, vidi: q.left >= t.left - 1 && q.right <= innerWidth - 24,
    naslov: document.querySelector('main h1').textContent, pod: document.querySelector('main .ms-sub').textContent, traka: [...document.querySelectorAll('.bbar .on')].map(e => e.textContent) };
};

(async () => {
  const b = await chromium.launch({ args: ['--allow-file-access-from-files'] }), out = [];
  if (process.argv[2] === 'red') {
    for (const f of process.argv.slice(3)) for (const w of [320, 390]) {
      const c = await b.newContext({ viewport: { width: w, height: 844 }, isMobile: true, hasTouch: true }), p = await c.newPage(), greske = [];
      p.on('pageerror', e => greske.push(String(e).slice(0, 200)));
      await p.goto('file://' + f); await p.evaluate(() => document.fonts.ready);
      out.push({ f, greske, ...await p.evaluate(red) });
      await c.close();
    }
    console.log(JSON.stringify(out));
    return b.close();
  }
  if (process.argv[2] === 'dio') {
    const sel = process.argv[3];
    for (const f of process.argv.slice(4)) for (const w of [320, 360, 390, 1280]) {
      const c = await b.newContext({ viewport: { width: w, height: w < 700 ? 844 : 900 }, isMobile: w < 700, hasTouch: w < 700 }), p = await c.newPage(), greske = [];
      p.on('pageerror', e => greske.push(String(e).slice(0, 200)));
      await p.goto('file://' + f); await p.evaluate(() => { document.querySelectorAll('#g-likv,.ds-b,.zns details').forEach(d => d.open = true); return document.fonts.ready });
      out.push({ f, greske, ...await p.evaluate(mjeri, sel), zalijepljeni: await p.evaluate(zalijepljeni, sel) });
      await c.close();
    }
    console.log(JSON.stringify(out));
    return b.close();
  }
  for (const f of process.argv.slice(2)) {
    for (const [w, js] of [[320, true], [360, true], [390, true], [390, false], [1280, true]]) {
      const c = await b.newContext({ viewport: { width: w, height: w < 700 ? 844 : 900 }, isMobile: w < 700, hasTouch: w < 700, javaScriptEnabled: js }), p = await c.newPage(), greske = [];
      await p.route('**/*', r => /^file:.*\.(html|woff2)$/.test(r.request().url()) ? r.continue() : r.abort('aborted'));       // a tap asks for a page and stays here
      p.on('pageerror', e => greske.push(String(e).slice(0, 200)));
      await p.goto('file://' + f);
      if (js) await p.evaluate(() => document.fonts.ready);
      out.push({ f, js, greske, ...await p.evaluate(mjeri), prst: js && await p.evaluate(prst) });
      if (js && w === 390 && f === process.argv[2] && await p.$('.ds-t')) {      // every dot with a name and every word of it, in the middle, and 12 px over the names and under Bitcoin's
        const mete = () => p.evaluate(() => { document.querySelector('.ds-t').scrollIntoView({ block: 'center' });
          return [...document.querySelectorAll('.ds-t a:has(text)')].flatMap(a => {
            const q = [...a.children].map(e => e.getBoundingClientRect()), x = q[1].left + q[1].width / 2, put = a.getAttribute('href');
            return [...q.map(r => [put, r.left + r.width / 2, r.top + r.height / 2]), [put, x, q.length > 2 ? q[1].top - 12 : q[1].bottom + 12]] }) });
        out.at(-1).dodir = [];
        for (let k = 0, n = (await mete()).length; k < n; k++) {
          const [put, x, y] = (await mete())[k], [r] = await Promise.all([p.waitForRequest(q => q.isNavigationRequest(), { timeout: 3000 }).catch(() => null), p.touchscreen.tap(x, y)]);
          out.at(-1).dodir.push([put, r && r.url().replace('file://', '')]);
        }
      }
      await c.close();
    }
  }
  console.log(JSON.stringify(out));
  await b.close();
})();
