// Token page before/after (revision 7.12., proposal 6): screens at 390 px, numbers and tables. A report, not a test.
// Usage: node scripts/tokenstranica_mjerenje.js <out.json> <name>=<file.html or https URL> ...
// A local file is opened with every network request refused (the page is measured as rendered, offline); a URL is one
// plain GET of a public page (no login, no form). Prints one JSON line per page and writes them all to <out.json>.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const COUNT = s => {   // the audit's (p3) rule, so the numbers compare: dates once each, then numeric tokens
  const DATE = /\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\.\s?\d{1,2}\.\s?\d{4}\.?|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4}\b/g;
  const dates = (s.match(DATE) || []).length;
  const nums = (s.replace(DATE, ' ').match(/(?<![A-Za-z0-9_@])[-+−]?[$€]?\d[\d.,]*(?:\s?(?:%|[kKMB]\b|×|x\b|\$))?/g) || [])
    .filter(x => /\d/.test(x)).length;
  return nums + dates;
};

async function measure(page) {
  return page.evaluate(COUNT_SRC => {
    const COUNT = eval(COUNT_SRC);
    const VH = window.innerHeight;
    const main = document.querySelector('main') || document.body;
    const vis = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
    const visTables = [...main.querySelectorAll('table')].filter(t => vis(t) && !t.closest('details:not([open])')).length;
    const text = (main.innerText || '').replace(/\s+/g, ' ');
    const h = document.documentElement.scrollHeight;
    const fig = document.querySelector('figure.gf, .rq.rq-ch, .tc');
    const verdict = document.querySelector('#presuda');
    const top = el => el ? Math.round(el.getBoundingClientRect().top + window.scrollY) : null;
    return { height: h, screens: +(h / VH).toFixed(1), numbers: COUNT(text), tables_visible: visTables,
             tables_in_html: main.querySelectorAll('table').length, chart_top: top(fig), verdict_top: top(verdict),
             details_more: document.querySelectorAll('details.tkv-more').length };
  }, COUNT.toString());
}

(async () => {
  const [, , out, ...items] = process.argv;
  const browser = await chromium.launch();
  const rows = [];
  for (const it of items) {
    const i = it.indexOf('=');
    const name = it.slice(0, i), src = it.slice(i + 1);
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, isMobile: true,
                                           hasTouch: true, timezoneId: 'Europe/Zagreb' });
    const page = await ctx.newPage();
    const local = !/^https:\/\//.test(src);
    if (local) await page.route('**/*', r => r.request().url().startsWith('file:') ? r.continue() : r.abort());
    try {
      await page.goto(local ? 'file://' + path.resolve(src) : src, { waitUntil: 'load', timeout: 60000 });
      await page.addStyleTag({ content: '#cc{display:none!important}' });   // the cookie bar is not the page
      await page.waitForTimeout(300);
      const closed = await measure(page);
      await page.evaluate(() => document.querySelectorAll('details').forEach(d => { d.open = true; }));
      await page.waitForTimeout(200);
      const all = await measure(page);
      const row = { name, src: local ? path.basename(src) : src, closed, everything_open: all };
      rows.push(row);
      console.log(JSON.stringify(row));
    } catch (e) {
      rows.push({ name, src, error: String(e).slice(0, 200) });
      console.log(JSON.stringify(rows[rows.length - 1]));
    }
    await ctx.close();
  }
  await browser.close();
  fs.writeFileSync(out, JSON.stringify(rows, null, 1));
})();
