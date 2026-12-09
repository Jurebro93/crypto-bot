// tests/test_makrosit_offline: the Macro situation page at 372 px (phone) and 1280 px: the page never scrolls sideways,
// no element sticks out of the viewport, no JS errors. Opens a rendered HTML file (file://); every network request
// is blocked, so only the page itself runs. Screenshots go to the folder given as the second argument.
//   node tests/makro_playwright.js <file.html> [screenshot dir]
const { chromium } = require('playwright');
const path = require('path');

const [FILE, SHOTS] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch();
  const out = [];
  for (const [w, mobile] of [[372, true], [1280, false]]) {
    const errors = [];
    const ctx = await browser.newContext({ viewport: { width: w, height: 900 }, isMobile: mobile, hasTouch: mobile });
    const page = await ctx.newPage();
    await page.route('**/*', r => (r.request().url().startsWith('file:') ? r.continue() : r.abort()));
    page.on('pageerror', e => errors.push(String(e).slice(0, 200)));
    await page.goto('file://' + path.resolve(FILE), { waitUntil: 'load' });
    await page.waitForTimeout(400);
    const rep = await page.evaluate(() => {
      const vw = document.documentElement.clientWidth;
      const wide = [];
      for (const el of document.querySelectorAll('main *')) {
        const r = el.getBoundingClientRect();
        if (r.width && r.right > vw + 1 && !el.closest('.tw,.tsc,.secnav,details:not([open])')) wide.push(el.tagName + '.' + el.className + '<' + (el.parentElement.className||el.parentElement.tagName) + ':' + (el.textContent||'').trim().slice(0,20));
      }
      return { vw, scroll: document.documentElement.scrollWidth, wide: wide.slice(0, 10),
               cards: document.querySelectorAll('.msc').length, more: !!document.querySelector('details.ms-more') };
    });
    // 8.12.: open the closed "More" block (every card is inside it) and check again
    rep.wide_open = await page.evaluate(() => {
      for (const d of document.querySelectorAll('details.ms-more')) d.open = true;
      const vw = document.documentElement.clientWidth, wide = [];
      for (const el of document.querySelectorAll('main *')) {
        const r = el.getBoundingClientRect();
        if (r.width && r.right > vw + 1 && !el.closest('.tw,.tsc,.secnav,details:not([open])')) wide.push(el.tagName + '.' + el.className + '<' + (el.parentElement.className||el.parentElement.tagName) + ':' + (el.textContent||'').trim().slice(0,20));
      }
      return wide.slice(0, 10);
    });
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/makro_${w}.png`, fullPage: true });
    out.push({ w, ...rep, errors });
    await ctx.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})();
