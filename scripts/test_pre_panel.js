// Test panel "Tín hiệu sắp tới" (PRE-ALERT)
const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
  await page.goto('http://localhost:8765/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  await page.evaluate(() => {
    const o = document.getElementById('obScrim');
    if (o) o.setAttribute('hidden', '');
  });
  await page.waitForTimeout(500);

  const fake = [
    { tf: '5', mode: 'B', side: -1, distance: 0.84, band: 1766.2, price: 1767.04, n_agree: 4, atr_len: 10, time: '05/12 11:30' },
    { tf: '5', mode: 'A', side: 1, distance: 1.95, band: 1769.9, price: 1767.95, n_agree: 3, atr_len: 20, time: '05/12 11:30' },
  ];

  await page.evaluate((items) => {
    const card = document.getElementById('preCard');
    const grid = document.getElementById('preGrid');
    card.hidden = false;
    const thr = 2.0;
    grid.innerHTML = items.map(p => {
      const isLong = Number(p.side) > 0;
      const pct = Math.max(0, Math.min(100, (1 - Number(p.distance) / thr) * 100));
      return '<div class="pre-item ' + (isLong ? 'is-long' : 'is-short') + '">' +
        '<div class="pre-top">' +
          '<span class="pre-side">' + (isLong ? 'LONG' : 'SHORT') + '</span>' +
          '<span class="badge badge-outline">' + p.tf + 'm</span>' +
          '<span class="badge badge-outline">Mode ' + p.mode + '</span>' +
          '<span class="pre-meta">' + p.time + '</span>' +
        '</div>' +
        '<div class="pre-dist"><span class="pre-dist-v">' + p.distance.toFixed(2) + '</span>' +
          '<span class="pre-dist-u">điểm còn tới đường ST</span></div>' +
        '<div class="pre-bar"><i style="width:' + pct.toFixed(0) + '%"></i></div>' +
        '<div class="pre-detail">' +
          '<span>Giá <b>' + p.price.toFixed(1) + '</b></span>' +
          '<span>Đường ST <b>' + p.band.toFixed(1) + '</b></span>' +
          '<span>' + p.n_agree + '/4 đường cùng hướng</span>' +
          '<span>ATR ' + p.atr_len + '</span>' +
        '</div></div>';
    }).join('');
    document.getElementById('preSub').textContent = 'giá đang áp sát đường Supertrend (ngưỡng 2.0 điểm)';
  }, fake);

  await page.waitForTimeout(600);
  await page.locator('#preCard').screenshot({ path: '.playwright-mcp/pre-panel.png', scale: 'css' });

  const check = await page.evaluate(() => ({
    hscroll: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    itemOverflow: Array.from(document.querySelectorAll('.pre-item')).some(el => el.scrollWidth > el.clientWidth + 2),
    items: document.querySelectorAll('.pre-item').length,
  }));

  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(500);
  await page.locator('#preCard').screenshot({ path: '.playwright-mcp/pre-panel-mobile.png', scale: 'css' });
  const mob = await page.evaluate(() => ({
    hscroll: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    itemOverflow: Array.from(document.querySelectorAll('.pre-item')).some(el => el.scrollWidth > el.clientWidth + 2),
  }));

  console.log(JSON.stringify({ desktop: check, mobile: mob }, null, 2));
  await browser.close();
})();
