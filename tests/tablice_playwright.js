// tests/test_tablice_offline.Browser: a page with a wide table from html.table() and a wide table built by hand, at
// 390 px. The page itself never scrolls sideways; each table scrolls in its own box and its first column stays put.
//   node tests/tablice_playwright.js <url>
const { chromium } = require('playwright');

const [URL_] = process.argv.slice(2);

(async () => {
  const errors = [];
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  await ctx.addInitScript(() => { try { localStorage.setItem('cols:view', 'table'); } catch (e) {} });
  const page = await ctx.newPage();
  const base = new URL(URL_).origin;
  await page.route('**/*', r => (r.request().url().startsWith(base) ? r.continue() : r.abort()));
  page.on('pageerror', e => errors.push(String(e).slice(0, 200)));
  await page.goto(URL_, { waitUntil: 'load' });
  await page.waitForTimeout(400);
  const rep = await page.evaluate(async () => {
    const out = { vw: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth, tables: [] };
    for (const id of ['helper', 'hand']) {
      const t = document.getElementById(id);
      const box = t.parentElement;
      const first = t.querySelector('tbody tr td');
      const x0 = first.getBoundingClientRect().left;
      box.scrollLeft = 200;
      box.dispatchEvent(new Event('scroll'));
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const second = t.querySelector('tbody tr td:nth-child(2)');
      out.tables.push({ id, box: box.className, boxW: box.clientWidth, inner: box.scrollWidth, scrolled: box.scrollLeft,
                        firstMoved: Math.round(first.getBoundingClientRect().left - x0),
                        secondMoved: Math.round(second.getBoundingClientRect().left - x0),
                        pos: getComputedStyle(first).position, shadow: box.classList.contains('sx') });
    }
    return out;
  });
  await browser.close();
  console.log(JSON.stringify({ errors, ...rep }));
})();
