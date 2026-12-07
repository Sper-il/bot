/* =====================================================================
   Bảng Supertrend VN30F1M — shadcn/ui + MagicUI
   ===================================================================== */
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = (v, d=1) => v == null ? "–" : Number(v).toLocaleString("en-US", {minimumFractionDigits:d, maximumFractionDigits:d});
const tfName = tf => Number(tf) === 60 ? "1 giờ" : tf + " phút";
const REASON = {SL_ST:"Gãy đường Supertrend", SL_CANDLE:"Gãy nến vào lệnh", TP:"Chốt lời", EOD:"Hết phiên", OVERNIGHT:"Qua ngày"};
const EVNAME = {ENTRY_SIGNAL:"Tín hiệu vào lệnh", FILLED:"Đã vào lệnh", EXIT_SIGNAL:"Tín hiệu thoát", CLOSED:"Đã thoát lệnh", SKIPPED:"Bỏ qua tín hiệu", PRE_SIGNAL:"Sắp có điểm vào lệnh"};

let state = null, selected = null, lastSig = "", chart, candle, lineSeries = [], priceLines = [];
let lastOkAt = 0;
let connected = true;
try { selected = localStorage.getItem("st-tf"); } catch (e) {}

/* ---------- rasterize token -> rgb() cho lightweight-charts ----------
   lightweight-charts v4 KHÔNG parse được oklch() (lỗi "Cannot parse color").
   Canvas 1x1 chấp nhận oklch() native, nên rasterize rồi đưa rgb() vào chart.
   Giữ nguyên design system shadcn dựa trên oklch() ở toàn bộ CSS.        */
const _c = document.createElement("canvas"); _c.width = _c.height = 1;
const _x = _c.getContext("2d", { willReadFrequently: true });
function chartColor(cssValue) {
  if (!cssValue) return "rgb(0,0,0)";
  try {
    _x.clearRect(0, 0, 1, 1);
    _x.fillStyle = "#000";
    _x.fillStyle = cssValue;
    _x.fillRect(0, 0, 1, 1);
    const d = _x.getImageData(0, 0, 1, 1).data;
    return `rgb(${d[0]},${d[1]},${d[2]})`;
  } catch (e) { return "rgb(128,128,128)"; }
}
/* Lấy giá trị token đã rasterize sẵn (cache theo tên + theme) */
const _ccache = new Map();
function tok(name) {
  const key = name + "|" + (document.documentElement.classList.contains("dark") ? "d" : "l");
  if (_ccache.has(key)) return _ccache.get(key);
  const v = chartColor(getComputedStyle(document.documentElement).getPropertyValue(name).trim());
  _ccache.set(key, v);
  return v;
}
function clearTokCache() { _ccache.clear(); }

/* ---------- theme (light / dark) ---------- */
const SUN = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>';
const MOON = '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>';
function applyTheme(mode) {
  document.documentElement.classList.toggle("dark", mode === "dark");
  const ic = $("themeIcon"), lb = $("themeLabel");
  if (ic) ic.innerHTML = mode === "dark" ? SUN : MOON;
  if (lb) lb.textContent = mode === "dark" ? "Sáng" : "Tối";
  try { localStorage.setItem("st-theme", mode); } catch (e) {}
  clearTokCache();
  if (chart && candle) {
    chart.applyOptions({
      layout: { background: { type: "solid", color: tok("--card") }, textColor: tok("--muted-foreground") },
      grid: { vertLines: { color: tok("--chart-grid") }, horzLines: { color: tok("--chart-grid") } },
      rightPriceScale: { borderColor: tok("--border") },
      timeScale: { borderColor: tok("--border") }
    });
    candle.applyOptions({ upColor: tok("--up"), downColor: tok("--down"), wickUpColor: tok("--up"), wickDownColor: tok("--down") });
    lastSig = ""; drawChart();
  }
}
/* app.js được load bởi nhiều trang (index, settings, history).
   Các phần tử dashboard có thể không tồn tại -> bỏ qua an toàn. */
const on = (id, evt, fn) => {
  const el = $(id);
  if (el) el.addEventListener(evt, fn);
};

on("themeBtn", "click", () => {
  const mode = document.documentElement.classList.contains("dark") ? "light" : "dark";
  applyTheme(mode);
  savePref("theme", mode);      // lưu vào DB để mở máy khác/nền tảng khác vẫn giữ giao diện
});
on("jumpBt", "click", () => {
  const card = $("btcard");
  if (card) card.scrollIntoView({behavior:"smooth", block:"start"});
});
/* Lưu 1 preference vào DB (bỏ qua lỗi mạng: giao diện vẫn dùng localStorage) */
async function savePref(key, value){
  try {
    const res = await apiPost("/api/prefs", {key, value});
    if (me) me.prefs = res.prefs || (me.prefs || {});
  } catch (e) { /* không cần báo lỗi: đã lưu localStorage */ }
}
(function initTheme() {
  let mode = null;
  try { mode = localStorage.getItem("st-theme"); } catch (e) {}
  if (!mode) mode = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  applyTheme(mode);
})();
/* ---------- biểu đồ ---------- */
function initChart(){
  if (chart || typeof LightweightCharts === "undefined") return;
  chart = LightweightCharts.createChart($("chart"), {
    autoSize:true,
    layout:{background:{type:"solid", color:tok("--card")}, textColor:tok("--muted-foreground"),
      fontFamily:"Be Vietnam Pro, system-ui, sans-serif"},
    grid:{vertLines:{color:tok("--chart-grid")}, horzLines:{color:tok("--chart-grid")}},
    rightPriceScale:{borderColor:tok("--border")},
    timeScale:{borderColor:tok("--border"), timeVisible:true, secondsVisible:false},
    crosshair:{mode:0}
  });
  candle = chart.addCandlestickSeries({upColor:tok("--up"), downColor:tok("--down"), borderVisible:false,
    wickUpColor:tok("--up"), wickDownColor:tok("--down")});
}
/* Màu đường Supertrend lấy từ cùng token --up/--down với nến & badge.
   Gọi động (không cache ở module scope) để đổi theme vẫn đúng màu. */
const stUp = () => tok("--up"), stDn = () => tok("--down");
/* Vẽ mỗi đoạn xu hướng bằng một LineSeries riêng => ngắt hẳn tại nến đảo chiều.
   light-charts nối các điểm liên tiếp, nên dùng nhiều series là cách duy nhất
   để không có đoạn thẳng đứng giữa mức cũ và mức mới. */
function setSupertrendLines(t){
  lineSeries.forEach(s => chart.removeSeries(s));
  lineSeries = [];
  t.lines.forEach(pts => {
    if (!pts.length) return;
    let seg = [];
    let dir = null;
    const flush = () => {
      if (!seg.length) return;
      lineSeries.push(chart.addLineSeries({lineWidth:3, color: dir > 0 ? stUp() : stDn(),
        priceLineVisible:false, lastValueVisible:false, crosshairMarkerVisible:false}));
      lineSeries[lineSeries.length - 1].setData(seg);
      seg = [];
    };
    for (const p of pts){
      if (p.value == null) continue;             // phòng trường hợp có điểm rỗng
      if (dir !== null && p.dir !== dir){        // đảo chiều: chốt đoạn cũ, mở đoạn mới (không nối)
        flush();
      }
      dir = p.dir;
      seg.push({time:p.time, value:p.value});
    }
    flush();
  });
}
function drawChart(){
  const t = state.tf[selected];
  if (!t) return;
  if (!chart){
    $("chart").innerHTML = '<div class="empty"><div class="empty-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="m7 14 3-4 4 3 5-7"/></svg></div><div class="empty-t">Không tải được thư viện biểu đồ</div><div class="empty-d">Cần internet để tải lightweight-charts. Các thẻ khung giờ bên trên vẫn hoạt động.</div></div>';
    return;
  }
  // Server chỉ gửi candles/lines cho khung đang chọn; payload "slim" của các
  // khung khác không có candles => không vẽ được, để nguyên chart hiện tại.
  if (!t.candles || !t.candles.length) return;
  const lc = t.candles[t.candles.length - 1];
  const sig = selected + "|" + t.bar_time + "|" + t.close + "|" + lc.high + "|" + lc.low + "|" + JSON.stringify(t.modes);
  if (sig === lastSig) return;
  const firstDraw = lastSig === "" || !lastSig.startsWith(selected + "|");
  lastSig = sig;
  const range = firstDraw ? null : chart.timeScale().getVisibleLogicalRange();
  candle.setData(t.candles);
  const up = tok("--up"), dn = tok("--down");
  setSupertrendLines(t);
  priceLines.forEach(l => candle.removePriceLine(l)); priceLines = [];
  Object.entries(t.modes).forEach(([m, md]) => {
    if (!md.pos) return;
    const s = md.pos.side > 0 ? "Long" : "Short";
    priceLines.push(candle.createPriceLine({price:md.pos.entry, color:tok("--info"), lineWidth:1, lineStyle:0, axisLabelVisible:true, title:`${m} ${s}`}));
    if (md.pos.tp) priceLines.push(candle.createPriceLine({price:md.pos.tp, color:up, lineWidth:1, lineStyle:2, axisLabelVisible:true, title:`${m} TP`}));
    priceLines.push(candle.createPriceLine({price:md.pos.sl_st, color:dn, lineWidth:1, lineStyle:2, axisLabelVisible:true, title:`${m} SL`}));
  });
  if (range) chart.timeScale().setVisibleLogicalRange(range); else chart.timeScale().fitContent();
  $("chartTitle").textContent = `VN30F1M · ${tfName(selected)}`;
  $("chartSub").textContent = `Nến gần nhất ${t.bar_time} (cập nhật realtime)`;
}
/* ---------- thang Supertrend (4 dòng rõ ràng) ---------- */
function ladder(t){
  const cur = t.current.filter(c => c.value != null);
  if (!cur.length) return "";
  const rows = cur.slice().sort((a,b) => a.length - b.length).map(c => {
    const dy = c.value - t.close;
    const isUp = c.dir > 0;
    const near = Math.abs(dy) < 0.05 ? "tại giá" : (dy > 0 ? "trên giá" : "dưới giá");
    const pos = `${near} · ${fmt(Math.abs(dy / t.close * 100), 2)}%`;
    const dir = isUp ? "Tăng" : "Giảm";
    return `<div class="st-row ${isUp?"up":"down"}"><span class="st-k">ATR ${c.length}</span>` +
      `<span class="st-v">${fmt(c.value)}</span><span class="st-d">${dir} · ${pos}</span>` +
      `<span class="st-ar">${isUp?"▲":"▼"}</span></div>`;
  }).join("");
  return `<div class="st-ladder">${rows}</div>`;
}

function verdict(t){
  const u = t.current.filter(c => c.dir > 0).length, n = t.current.length;
  if (u === n) return ['up', `Tăng ${n}/${n}`];
  if (u === 0) return ['down', `Giảm ${n}/${n}`];
  return ['mix', `${u} tăng · ${n-u} giảm`];
}

/* Mode A và Mode B là CÙNG một chiến lược, chỉ khác điều kiện vào lệnh:
   A = cả 4 đường Supertrend cùng đổi hướng
   B = đường gần giá nhất bị phá (sau khi cả 4 đường cùng phía)
   Vì vậy nhãn hiển thị mô tả điều kiện vào lệnh thay vì chữ A/B trừu tượng. */
const MODE_NAME = {A: "Cả 4 đường", B: "Đường gần nhất"};
const MODE_NAME_SHORT = {A: "Cả 4", B: "Gần nhất"};
const modeLabel = m => MODE_NAME[m] || `Mode ${m}`;

function modeLine(m, md){
  const tip = m === "A"
    ? "Vào lệnh khi cả 4 đường Supertrend cùng đổi hướng"
    : "Vào lệnh khi đường Supertrend gần giá nhất bị phá (trước đó cả 4 đường cùng phía)";
  let body, sigCls = "is-wait", sigTxt = "Chờ";
  if (md.pos){
    const long = md.pos.side > 0;
    sigCls = long ? "is-up" : "is-down";
    sigTxt = long ? "Long" : "Short";
    body = `vào <span class="num">${fmt(md.pos.entry)}</span>` +
           ` · TP <span class="num">${fmt(md.pos.tp)}</span> · SL <span class="num">${fmt(md.pos.sl_st)}</span>` +
           (md.pending_exit ? ` <span class="badge badge-warn">sắp thoát</span>` : "");
  } else if (md.pending_entry){
    const isLong = md.pending_entry === "LONG";
    sigCls = isLong ? "is-up" : "is-down";
    sigTxt = isLong ? "Long" : "Short";
    body = `ở giá mở nến kế tiếp`;
  } else {
    body = `<span class="idle">Chưa có tín hiệu</span>`;
  }
  return `<div class="mode-sig ${sigCls}">` +
           `<span class="sig-txt">${sigTxt}</span>` +
           `<span class="sig-detail">${body}</span>` +
           `<span class="m" title="${tip}">${esc(modeLabel(m))}</span>` +
           `</div>`;
}

function renderTFs(){
  const box = $("tfs");
  const keys = tfKeys();
  if (!keys.length){
    const errTxt = state.meta && state.meta.error;
    box.innerHTML = errTxt
      ? `<div class="card" style="padding:0"><div class="empty">
      <div class="empty-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg></div>
      <div class="empty-t">Không tải được dữ liệu nến</div>
      <div class="empty-d">${esc(errTxt)}</div></div></div>`
      : `<div class="card" style="padding:0"><div class="empty">
      <div class="empty-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg></div>
      <div class="empty-t">Đang nạp lịch sử nến</div>
      <div class="empty-d">Đang tính Supertrend. Nếu màn hình này kéo dài, hãy kiểm tra nguồn dữ liệu.</div>
      <div class="skel-row" aria-hidden="true">
        <span class="skeleton skel-line w70"></span>
        <span class="skeleton skel-line w45"></span>
      </div></div></div>`;
    return;
  }
  const html = keys.map(k => {
    const t = state.tf[k], [cls, txt] = verdict(t);
    const isMain = k === String(state.config.main_tf);
    return `<button class="tf${isMain ? "" : " ref"}${k === selected ? " shine-border on" : ""}" data-tf="${k}" aria-pressed="${k === selected}">
      <div class="tf-head"><span class="tf-name">${tfName(k)}${isMain ? '<span class="badge badge-default">Khung chính</span>' : '<span class="badge badge-mute">tham chiếu</span>'}</span><span class="badge ${cls === 'up' ? 'badge-up-solid' : cls === 'down' ? 'badge-down-solid' : 'badge-mute'}">${txt}</span></div>
      <div class="tf-body">
        <div class="tf-sub">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
          Nến đóng ${esc(t.bar_time)}
        </div>
        ${ladder(t)}
        <div class="modes">
          <div class="modes-h">Điều kiện vào lệnh</div>
          ${Object.entries(t.modes).map(([m, md]) => modeLine(m, md)).join("")}
        </div>
      </div>
    </button>`;
  }).join("");
  if (box.dataset.sig === html) return;
  box.dataset.sig = html; box.innerHTML = html;
  box.querySelectorAll(".tf").forEach(b => b.addEventListener("click", () => {
    selected = b.dataset.tf; lastSig = "";
    try { localStorage.setItem("st-tf", selected); } catch (e) {}
    savePref("main_tf", selected);   // ghi nhớ khung đang xem vào DB
    render();
  }));
}
/* ---------- MagicUI marquee: dải giá các khung chạy ngang ---------- */
function renderMarquee(keys){
  const items = keys.map(k => {
    const t = state.tf[k];
    if (!t) return "";
    const d = t.close - t.prev_close;
    const cls = d >= 0 ? "up" : "down";
    const [vcls, vtxt] = verdict(t);
    return `<span class="m-item"><b>${tfName(k)}</b>` +
           `<span class="${cls}">${fmt(t.close)}</span>` +
           `<span class="${cls}">${d >= 0 ? "▲" : "▼"}${fmt(Math.abs(d))}</span>` +
           `<span class="badge ${vcls === 'up' ? 'badge-up-solid' : vcls === 'down' ? 'badge-down-solid' : 'badge-mute'}">${vtxt}</span></span>`;
  }).join("");
  $("mPrice").innerHTML = items;
  $("mPrice2").innerHTML = items;
}

/* ---------- đầu trang ---------- */
function renderTop(){
  const meta = state.meta || {};
  const cfg = state.config;
  $("sym").textContent = cfg.symbol;
  $("tfMainBadge").textContent = `Khung chính ${tfName(cfg.main_tf)}`;
  $("symSub").innerHTML =
    `Hệ số <b>${cfg.factor}</b><i>·</i>ATR ${cfg.atr.join("/")}<i>·</i>TP <b>3 mức gợi ý</b><i>·</i>SL lọc <b>&lt; ${cfg.max_sl} điểm</b>`;
  const keys = tfKeys();
  if (keys.length){
    const t = state.tf[keys[0]], d = t.close - t.prev_close;
    const p = $("price");
    const newTxt = fmt(t.close);
    // Flash nền khi giá đổi chiều (MagicUI-style micro-interaction)
    if (p.textContent !== newTxt && p.textContent !== "–"){
      const prev = Number(String(p.textContent).replace(/,/g, ""));
      const box = document.querySelector(".price-box");
      box.classList.remove("flash-up", "flash-down");
      void box.offsetWidth;                     // ép reflow để animation chạy lại
      box.classList.add(prev < t.close ? "flash-up" : "flash-down");
    }
    p.textContent = newTxt;
    $("chg").innerHTML = `${d >= 0
      ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m18 15-6-6-6 6"/></svg>'
      : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>'}` +
      ` ${fmt(Math.abs(d))}`;
    $("chg").className = "chg " + (d >= 0 ? "up" : "down");
    renderMarquee(keys);
  }
  const stale = lastOkAt && (Date.now() - lastOkAt > 15000);
  const st = stale ? "disconnected" : (meta.status || "starting");
  const idle = st === "idle";
  const label = idle ? "Đang chờ phiên (nghỉ)" : stale ? "Mất kết nối với bot" : ({ok:"Đang quét", error:"Lỗi lấy dữ liệu", starting:"Đang khởi động"}[st] || st);
  const pillCls = stale || st === "error" ? "is-error" : idle || st === "starting" ? "is-wait" : "is-ok";
  $("statusPill").className = `status-pill ${pillCls}`;
  $("statusPill").title = stale ? "Không nhận được dữ liệu trong 15 giây qua" : label;
  $("statusPill").innerHTML = `<span class="dot ${idle ? "wait" : st}"></span><b>${label}</b>`;

  let n = "";
  if (!connected){
    n += `<div class="alert alert-danger">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>
      <div class="alert-body"><div class="alert-title">Chưa kết nối được tới bot</div>
      Hãy chạy <code>python src/vn30_supertrend_bot.py ui</code> rồi tải lại trang.</div></div>`;
  } else if (meta.error) {
    n += `<div class="alert alert-danger">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>
      <div class="alert-body"><div class="alert-title">Không lấy được dữ liệu</div>
      Bot sẽ thử lại sau vài giây.<small>${esc(meta.error)}</small></div></div>`;
  } else if (meta.lag_min > cfg.max_lag) {
    n += `<div class="alert alert-warn">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>
      <div class="alert-body"><div class="alert-title">Dữ liệu đang trễ</div>
      Trễ khoảng ${meta.lag_min} phút so với thị trường nên tín hiệu có thể đến muộn. Hãy kiểm tra nguồn dữ liệu.</div></div>`;
  } else if (!keys.length) {
    n += `<div class="alert alert-info">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>
      <div class="alert-body"><div class="alert-title">Đang nạp lịch sử nến</div>
      Đang tính Supertrend. Nếu màn hình này kéo dài, hãy kiểm tra nguồn dữ liệu trong cửa sổ chạy bot.</div></div>`;
  }
  if (n) $("notice").innerHTML = n; else $("notice").innerHTML = "";
}

/* ---------- nhật ký + lệnh ---------- */
function renderLog(){
  const ev = state.events || [];
  $("evCount").textContent = ev.length ? `${ev.length} gần nhất` : "";
  if (!ev.length){
    $("log").innerHTML = `<div class="empty">
      <div class="empty-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l3 8 4-16 3 8h4"/></svg></div>
      <div class="empty-t">Chưa có tín hiệu nào</div>
      <div class="empty-d">Khi có nến đóng thoả điều kiện, tín hiệu sẽ hiện ở đây và gửi qua Telegram.</div></div>`;
    return;
  }
  $("log").innerHTML = ev.map(e => {
    const txt = String(e.text || "");
    const body = txt.split("\n").slice(1).join("\n");
    const side = txt.includes("LONG") ? "long" : txt.includes("SHORT") ? "short" : "";
    const badgeCls = e.type === "ENTRY_SIGNAL" || e.type === "FILLED" ? "badge-up"
                    : e.type === "EXIT_SIGNAL" || e.type === "CLOSED" ? "badge-down"
                    : e.type === "SKIPPED" ? "badge-warn"
                    : e.type === "PRE_SIGNAL" ? "badge-warn" : "badge-mute";
    // 3 mức TP gợi ý -> chip gọn, không cần đọc text
    const tpOpts = Array.isArray(e.tp_options) ? e.tp_options : [];
    const tpChips = tpOpts.length
      ? `<div class="tp-chips">${tpOpts.map((o, i) => `
          <span class="tp-chip" title="${esc(o.label || o.mode || "")}">
            <b>${i + 1}</b> ${esc(o.label || o.mode || "")}
            <i class="mono">${fmt(o.price)}</i>
            ${o.points != null ? `<em>${o.points >= 0 ? "+" : ""}${fmt(o.points)}đ</em>` : ""}
          </span>`).join("")}</div>`
      : "";
    return `<div class="ev${side ? " is-" + side : ""}">
      <div class="ev-h">
        <span class="ev-tags">
          ${side ? `<span class="badge ${side === "long" ? "badge-up" : "badge-down"}">${side === "long" ? "LONG" : "SHORT"}</span>` : ""}
          <span class="badge ${badgeCls}">${esc(EVNAME[e.type] || e.type)}</span>
          <span class="badge badge-outline">${tfName(e.tf)}</span>
          <span class="badge badge-outline" title="${esc(modeLabel(e.mode))}">${esc(MODE_NAME_SHORT[e.mode] || ("Mode " + e.mode))}</span>
        </span>
        <time>${esc(e.time)}</time>
      </div>
      ${tpChips}
      <pre>${esc(body)}</pre>
    </div>`;
  }).join("");
}

function renderTrades(){
  const tr = state.trades || [];
  const tot = tr.reduce((a, t) => a + t.points, 0), win = tr.filter(t => t.points > 0).length;
  const grossProfit = tr.filter(t => t.points > 0).reduce((a, t) => a + t.points, 0);
  const grossLoss = tr.filter(t => t.points < 0).reduce((a, t) => a - t.points, 0);
  const pf = grossLoss > 0 ? grossProfit / grossLoss : null;
  $("sum").innerHTML = tr.length
    ? `<div class="stat"><div class="stat-l">Số lệnh</div><div class="stat-v">${tr.length}</div></div>
       <div class="stat"><div class="stat-l">Tỷ lệ thắng</div><div class="stat-v">${fmt(win / tr.length * 100, 0)}%</div></div>
       <div class="stat"><div class="stat-l">Tổng điểm</div><div class="stat-v ${tot >= 0 ? 'up' : 'down'}">${tot >= 0 ? "+" : ""}${fmt(tot)}</div></div>
       <div class="stat" data-tip="Điểm trung bình mỗi lệnh"><div class="stat-l">TB/lệnh</div><div class="stat-v">${fmt(tot / tr.length, 2)}</div></div>
       <div class="stat" data-tip="Profit Factor = tổng lãi / tổng lỗ; ∞ = không có lệnh lỗ"><div class="stat-l">PF</div><div class="stat-v">${pf == null ? "∞" : fmt(pf, 2)}</div></div>
       <div class="stat"><div class="stat-l">Thắng / Thua</div><div class="stat-v">${win} / ${tr.length - win}</div></div>`
    : `<div class="stat" style="grid-column:1/-1"><div class="idle">Chưa có lệnh nào đóng trong phiên chạy này.</div></div>`;
  bindTableTips($("sum"));
  $("trades").innerHTML = tr.length ? tr.map(t => `<tr>
    <td>${esc(t.exit_time)}</td><td>${tfName(t.tf)}</td><td title="${esc(modeLabel(t.mode))}">${esc(MODE_NAME_SHORT[t.mode] || t.mode)}</td>
    <td><span class="badge ${t.side === "LONG" ? "badge-up" : "badge-down"}">${t.side === "LONG" ? "Long" : "Short"}</span></td>
    <td class="r">${fmt(t.entry)}</td><td class="r">${fmt(t.exit)}</td><td>${esc(REASON[t.reason] || t.reason)}</td>
    <td class="r ${t.points >= 0 ? "up" : "down"}">${t.points >= 0 ? "+" : ""}${fmt(t.points)}</td></tr>`).join("")
    : `<tr><td colspan="8" style="padding:0"><div class="empty" style="padding:28px 20px">
        <div class="empty-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 6H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><path d="M15 18l6-6-6-6"/></svg></div>
        <div class="empty-t">Chưa có lệnh nào đóng</div>
        <div class="empty-d">Chưa có lệnh nào đóng trong phiên chạy này.</div></div></td></tr>`;
}
/* ---------- tooltip dùng chung ----------
   Header bảng nằm trong vùng overflow:auto nên ::after bị cắt.
   Với các header bảng, ta hiển thị tooltip trong một lớp overlay cố định. */
let tipEl = null;
function showTableTip(anchor, text){
  if (!tipEl){
    tipEl = document.createElement("div");
    tipEl.className = "tip-overlay";
    document.body.appendChild(tipEl);
  }
  tipEl.textContent = text;
  tipEl.hidden = false;
  const r = anchor.getBoundingClientRect();
  const w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  let left = r.left + r.width / 2 - w / 2;
  left = Math.max(8, Math.min(left, window.innerWidth - w - 8));
  let top = r.bottom + 6;
  if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);
  tipEl.style.left = left + "px";
  tipEl.style.top = top + "px";
}
function hideTableTip(){ if (tipEl) tipEl.hidden = true; }
function bindTableTips(scope){
  scope.querySelectorAll("[data-tip]:not(.tip)").forEach(th => {
    if (th.dataset.tipBound) return;          // tránh gắn listener lặp lại mỗi vòng render
    th.dataset.tipBound = "1";
    th.setAttribute("tabindex", "0");
    th.addEventListener("mouseenter", () => showTableTip(th, th.dataset.tip));
    th.addEventListener("mouseleave", hideTableTip);
    th.addEventListener("focus", () => showTableTip(th, th.dataset.tip));
    th.addEventListener("blur", hideTableTip);
  });
}

/* ---------- render + polling ---------- */
const tfKeys = () => {
  const configured = (state.config.timeframes || []).map(String);
  const avail = configured.filter(k => state.tf[k]);
  return avail.length ? avail : Object.keys(state.tf).sort((a, b) => a - b);
};

/* ---------- Panel "Tín hiệu sắp tới" (PRE-ALERT) ---------- */
function renderPre(preOverride){
  const card = $("preCard");
  if (!card) return;
  // preOverride: dict (từ SSE) hoặc undefined (lấy từ state)
  let items;
  if (preOverride && !Array.isArray(preOverride)){
    items = Object.values(preOverride || {});
  } else {
    items = state.pre || [];
  }
  const thr = (state.config && state.config.pre_alert_distance) || 0;
  if (!items.length || !thr){
    card.hidden = true;
    $("preGrid").innerHTML = "";
    return;
  }
  card.hidden = false;
  $("preSub").textContent = `giá đang áp sát đường Supertrend (ngưỡng ${fmt(thr, 1)} điểm)`;
  $("preGrid").innerHTML = items.map(p => {
    const isLong = Number(p.side) > 0;
    const pct = Math.max(0, Math.min(100, (1 - Number(p.distance) / thr) * 100));
    const agree = p.n_agree ? `${p.n_agree}/4 đường cùng hướng` : "";
    const atr = p.atr_len ? `ATR ${p.atr_len}` : "";
    return `<div class="pre-item ${isLong ? "is-long" : "is-short"}">
      <div class="pre-top">
        <span class="pre-side">${isLong ? "LONG" : "SHORT"}</span>
        <span class="badge badge-outline">${esc(tfName(p.tf))}</span>
        <span class="badge badge-outline">${esc(MODE_NAME_SHORT[p.mode] || ("Mode " + p.mode))}</span>
        <span class="pre-meta">${esc(p.time || "")}</span>
      </div>
      <div class="pre-dist">
        <span class="pre-dist-v">${fmt(p.distance, 2)}</span>
        <span class="pre-dist-u">điểm còn tới đường ST</span>
      </div>
      <div class="pre-bar"><i style="width:${pct.toFixed(0)}%"></i></div>
      <div class="pre-detail">
        <span>Giá <b>${fmt(p.price, 1)}</b></span>
        <span>Đường ST <b>${fmt(p.band, 1)}</b></span>
        ${agree ? `<span>${esc(agree)}</span>` : ""}
        ${atr ? `<span>${esc(atr)}</span>` : ""}
      </div>
    </div>`;
  }).join("");
}

function render(){
  if (!state) return;
  const keys = tfKeys();
  if (!selected || !state.tf[selected]) selected = keys[0] || null;
  renderTop(); renderTFs(); renderLog(); renderTrades(); renderPre();
  if (selected){
    // Chart vẽ đường Supertrend theo HƯỚNG (tăng/giảm), không theo từng ATR
    // => legend chỉ cần 2 màu đúng với dữ liệu thật, không liệt kê 4 ATR giống nhau.
    $("legend").innerHTML =
      `<span><i></i>Xu hướng tăng</span>` +
      `<span><i class="dn"></i>Xu hướng giảm</span>` +
      `<span class="pill">${tfName(selected)}</span>` +
      `<span class="lg-note">${state.config.atr.length} đường ATR (${state.config.atr.join(", ")})</span>`;
    initChart(); drawChart();
   }
}

/* ---------- cảnh báo realtime ---------- */
let seenEvents = null, soundOn = true, notifOn = false;
function ting(){
  if (!soundOn) return;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = "sine"; o.frequency.value = 880;
    g.gain.setValueAtTime(0.18, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.45);
    o.connect(g); g.connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.45);
  } catch (e) { /* trình duyệt có thể chặn audio trước khi tương tác */ }
}
const NOTIF_TYPES = ["ENTRY_SIGNAL", "FILLED", "EXIT_SIGNAL"];
function checkAlerts(){
  const ev = state.events || [];
  const key = e => [e.time, e.type, e.mode, e.tf].join("|");
  const keys = ev.map(key);
  if (seenEvents === null){ seenEvents = keys; return; }   // lần đầu: không báo tín hiệu cũ
  const fresh = ev.filter(e => !seenEvents.includes(key(e)) && NOTIF_TYPES.includes(e.type));
  seenEvents = keys;
  if (!fresh.length) return;
  const e = fresh[0], side = String(e.text || "").includes("LONG") ? "LONG" : "SHORT";
  const first = String(e.text || "").split("\n")[0].replace(/^[^A-ZÀ-ỹ]*/, "");
  const body = String(e.text || "").split("\n").slice(1).join("\n");
  const title = `${EVNAME[e.type] || e.type} ${side} · ${tfName(e.tf)}`;
  ting();
  if (notifOn && "Notification" in window && Notification.permission === "granted"){
    try { new Notification(title, {body: body || first, tag: key(e)}); } catch (err) {}
  }
}
on("notifBtn", "click", async () => {
  if (!("Notification" in window)){ const l = $("notifLabel"); if (l) l.textContent = "⚠️ Trình duyệt không hỗ trợ"; return; }
  const p = Notification.permission === "granted" ? "granted" : await Notification.requestPermission();
  notifOn = p === "granted";
  const lbl = $("notifLabel"); if (lbl) lbl.textContent = notifOn ? "Đã bật" : "Bật thông báo";
  $("notifBtn").classList.toggle("pulsate", notifOn);
  $("notifBtn").setAttribute("aria-pressed", String(notifOn));
  savePref("notif", notifOn ? "1" : "0");
  if (notifOn) new Notification("Đã bật cảnh báo Supertrend", {body: "Sẽ báo khi có tín hiệu mới."});
});

/* Chỉ yêu cầu phần dữ liệu của khung giờ đang xem => payload giảm mạnh.
   Server (dashboard_json) chỉ gửi candles/lines cho đúng 1 khung. */
let prefsApplied = false;          // đã áp khung từ DB chưa (cần state để biết khung nào đang chạy)
async function tick(){
  const url = selected ? `/api/state?tf=${encodeURIComponent(selected)}&limit=600` : "/api/state";
  try {
    const r = await fetch(url, {cache:"no-store"});
    if (!r.ok) throw new Error(r.status);
    state = await r.json(); lastOkAt = Date.now(); connected = true;
  } catch (e) {
    connected = false;
    if (!state){
      $("notice").innerHTML = `<div class="alert alert-danger">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>
        <div class="alert-body"><div class="alert-title">Chưa kết nối được tới bot</div>
        Hãy chạy <code>python src/vn30_supertrend_bot.py ui</code> rồi tải lại trang.</div></div>`;
      return;
    }
  }
  // Lần đầu có state: xác định khung bot đang chạy rồi mới áp khung đã lưu trong DB.
  if (!prefsApplied && state){
    prefsApplied = true;
    const p = (me && me.prefs) || {};
    const running = (state.config && state.config.timeframes) || [];
    const tf = String(p.main_tf || "");
    if (tf && (running.length ? running.map(String).includes(tf)
                             : Object.keys(state.tf).includes(tf))
        && tf !== selected){
      selected = tf;
      try { localStorage.setItem("st-tf", tf); } catch (e) {}
      lastSig = "";          // ép vẽ lại chart theo khung mới
    }
  }
  checkAlerts();
  render();
}
/* ---------- backtest ---------- */
let bt = null, btSel = null, btTimer = null;
const TPNAME = {rr:"Theo RR", swing:"Đỉnh/đáy gần nhất", prev_st:"Chu kỳ Supertrend trước"};
async function btLoad(){
  if (!$("btGo")) return;               // trang không có panel backtest -> bỏ qua
  try { bt = await (await fetch("/api/bt", {cache:"no-store"})).json(); } catch (e) { return; }
  renderBT();
  clearTimeout(btTimer);
  if (bt.status === "running") btTimer = setTimeout(btLoad, 1200);
}
async function btRun(){
  if (!$("btGo")) return;
  const tfs = [...document.querySelectorAll(".btTf:checked")].map(x => x.value).join(",");
  if (!tfs){ $("btMsg").innerHTML = '<div class="bt-note">Chọn ít nhất một khung giờ.</div>'; return; }
  const q = new URLSearchParams({tfs, max_sl:$("btSl").value, rr:$("btRr").value, slip:$("btSlip").value, days:$("btDays").value});
  $("btGo").disabled = true;
  try { await fetch("/api/bt/run?" + q, {cache:"no-store"}); }
  catch (e) { $("btGo").disabled = false; $("btMsg").innerHTML = '<div class="alert alert-danger"><div class="alert-body"><div class="alert-title">Không gọi được bot</div>Hãy kiểm tra bot còn đang chạy rồi thử lại.</div></div>'; return; }
  btSel = null; btLoad();
}
function equitySvg(c){
  if (!c || c.length < 2) return '<div class="empty" style="padding:14px 0"><div class="empty-t">Chưa đủ lệnh để vẽ đường vốn</div></div>';
  const W = 600, H = 180, L = 44, R = 8, T = 10, B = 20;
  const lo = Math.min(0, ...c), hi = Math.max(0, ...c), span = (hi - lo) || 1;
  const x = i => L + i / (c.length - 1) * (W - L - R), y = v => T + (hi - v) / span * (H - T - B);
  const pts = c.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const col = c[c.length-1] >= 0 ? tok("--up") : tok("--down");
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Đường tích luỹ điểm theo từng lệnh">
    <line x1="${L}" x2="${W-R}" y1="${y(0)}" y2="${y(0)}" stroke="${tok("--border")}" stroke-width="1" stroke-dasharray="4 3"/>
    <text x="${L-8}" y="${y(hi)+4}" text-anchor="end">${fmt(hi,0)}</text><text x="${L-8}" y="${y(lo)+4}" text-anchor="end">${fmt(lo,0)}</text>
    <text x="${L}" y="${H-4}">Lệnh 1</text><text x="${W-R}" y="${H-4}" text-anchor="end">Lệnh ${c.length}</text>
    <polyline points="${pts}" fill="none" stroke="${col}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
function renderBT(){
  if (!bt) return;
  if (!$("btGo")) return;               // trang không có panel backtest -> bỏ qua
  const running = bt.status === "running";
  $("btGo").disabled = running;
  const goIcon = $("btGoIcon");
  if (goIcon) goIcon.outerHTML = running
    ? '<span class="spinner" id="btGoIcon" aria-hidden="true"></span>'
    : '<svg id="btGoIcon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="6 3 20 12 6 21 6 3"/></svg>';
  const goLabel = $("btGoLabel");
  if (goLabel) goLabel.textContent = running ? "Đang chạy…" : "Chạy backtest";
  const bar = $("btBar");
  if (bar) { bar.hidden = !running; if (running && bar.firstChild) bar.firstChild.style.width = bt.progress + "%"; }
  let msg = "";
  if (running) msg = `<div class="bt-note">Đang chạy backtest… ${bt.progress}%</div>`;
  else if (bt.status === "error") msg = `<div class="alert alert-danger"><div class="alert-body"><div class="alert-title">Backtest không chạy được</div><small>${esc(bt.error)}</small></div></div>`;
  else if (bt.status === "idle") msg = `<div class="bt-note">Chọn khung giờ và thông số rồi bấm “Chạy backtest”. Tín hiệu xét theo giá đóng nến, vào lệnh ở giá mở nến kế tiếp.</div>`;
  $("btMsg").innerHTML = msg;
  const has = bt.status === "done" && bt.rows.length;
  $("btTableWrap").hidden = $("btEq").hidden = $("btTrWrap").hidden = !has;
  if (bt.info && bt.info.first) $("btInfo").textContent = `${bt.info.bars_1m.toLocaleString("en-US")} nến 1 phút · ${bt.info.first} – ${bt.info.last} · xong lúc ${bt.info.finished} · đã trừ trượt giá ${fmt($("btSlip").value,1)} điểm/chiều`;
  if (!has) return;
  const rows = bt.rows.slice().sort((a, b) => (b.total_pts ?? -1e9) - (a.total_pts ?? -1e9));
  if (!btSel || !bt.curves[btSel]) btSel = (rows.find(r => r.trades) || rows[0]).key;
  $("btRows").innerHTML = rows.map(r => r.trades ? `<tr class="pick" data-k="${esc(r.key)}" aria-selected="${r.key === btSel}">
    <td>${tfName(r.tf)}</td><td title="${esc(modeLabel(r.mode))}">${esc(MODE_NAME_SHORT[r.mode] || r.mode)}</td><td>${esc(TPNAME[r.tp] || r.tp)}</td><td class="r">${r.trades}</td><td class="r">${r.skipped}</td>
    <td class="r">${fmt(r.winrate,0)}%</td><td class="r strong ${r.total_pts >= 0 ? "up" : "down"}">${r.total_pts >= 0 ? "+" : ""}${fmt(r.total_pts)}</td>
    <td class="r strong">${fmt(r.avg_pts,2)}</td><td class="r strong">${r.pf == null ? "∞" : fmt(r.pf,2)}</td><td class="r">${fmt(r.max_dd)}</td></tr>`
    : `<tr><td>${tfName(r.tf)}</td><td title="${esc(modeLabel(r.mode))}">${esc(MODE_NAME_SHORT[r.mode] || r.mode)}</td><td>${esc(TPNAME[r.tp] || r.tp)}</td><td class="r" colspan="7" style="color:var(--muted-foreground)">Không có lệnh (bỏ qua ${r.skipped} tín hiệu do SL quá xa)</td></tr>`).join("");
  $("btRows").querySelectorAll(".pick").forEach(tr => tr.addEventListener("click", () => { btSel = tr.dataset.k; renderBT(); }));
  bindTableTips($("btTableWrap"));
  $("btEq").innerHTML = equitySvg(bt.curves[btSel]);
  const trs = bt.trades[btSel] || [];
  $("btTrades").innerHTML = trs.slice().reverse().map(t => `<tr><td>${esc(t.entry_time)}</td><td>${esc(t.exit_time)}</td>
    <td><span class="badge ${t.side === "LONG" ? "badge-up" : "badge-down"}">${t.side === "LONG" ? "Long" : "Short"}</span></td>
    <td class="r">${fmt(t.entry)}</td><td class="r">${fmt(t.exit)}</td><td>${esc(REASON[t.reason] || t.reason)}</td>
    <td class="r ${t.points >= 0 ? "up" : "down"}">${t.points >= 0 ? "+" : ""}${fmt(t.points)}</td></tr>`).join("");
}
on("btGo", "click", btRun);
btLoad();

/* =====================================================================
   DỮ LIỆU NGƯỜI DÙNG — onboarding + nhật ký lệnh
   ===================================================================== */
const OB_KEY = "st-onboarded";
const TF_OPTS = [3, 5, 15, 60];
const THEME_OPTS = [["light", "Sáng"], ["dark", "Tối"], ["auto", "Theo hệ thống"]];

let me = null;             // {user, prefs} từ /api/me
let obStep = 0;
// Không còn chọn kiểu TP: bot luôn gửi kèm 3 mức TP gợi ý trong cảnh báo.
let obChoice = {tf: "5", theme: "auto"};

/* ---------- gọi API ---------- */
async function apiGet(path){
  const r = await fetch(path, {cache:"no-store"});
  if (!r.ok) throw new Error("HTTP " + r.status);
  return r.json();
}
async function apiPost(path, payload){
  const r = await fetch(path, {
    method:"POST", cache:"no-store",
    headers:{"Content-Type":"application/json; charset=utf-8"},
    body:JSON.stringify(payload)
  });
  let data = null;
  try { data = await r.json(); } catch (e) { /* body rỗng */ }
  if (!r.ok || (data && data.ok === false)) throw new Error((data && data.error) || ("HTTP " + r.status));
  return data;
}

/* ---------- load user + prefs ---------- */
async function loadMe(){
  try {
    me = await apiGet("/api/me");
  } catch (e) {
    me = null;
  }
  applyPrefs();
  return me;
}
/* Cài đặt trong DB được ưu tiên; localStorage làm dự phòng khi chưa có DB. */
function applyPrefs(){
  const p = (me && me.prefs) || {};
  if (p.theme){
    const mode = p.theme === "auto"
      ? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
      : p.theme;
    applyTheme(mode);
  }
  if (p.main_tf){
    const tf = String(p.main_tf);
    // Chỉ áp dụng khung mà bot thực sự đang chạy. Nếu chưa có state thì để
    // tick() xử lý sau (lúc đó đã biết danh sách khung của bot).
    const known = state && state.tf && Object.keys(state.tf).length
      ? Object.keys(state.tf).includes(tf)
      : false;
    if (known) { selected = tf; try { localStorage.setItem("st-tf", tf); } catch (e) {} }
  }
  if (p.notif != null){
    notifOn = p.notif === "1" || p.notif === "true";
    $("notifLabel").textContent = notifOn ? "Đã bật" : "Bật thông báo";
    $("notifBtn").classList.toggle("pulsate", notifOn);
    $("notifBtn").setAttribute("aria-pressed", String(notifOn));
  }
}

/* ---------- helpers cho onboarding ---------- */
function chipGroup(box, opts, value, onPick){
  box.innerHTML = opts.map(([v, label]) =>
    `<button type="button" class="ob-chip${v === value ? " is-on" : ""}" data-v="${esc(String(v))}">${esc(label)}</button>`
  ).join("");
  box.querySelectorAll(".ob-chip").forEach(b => b.addEventListener("click", () => {
    box.querySelectorAll(".ob-chip").forEach(x => x.classList.remove("is-on"));
    b.classList.add("is-on");
    onPick(b.dataset.v);
  }));
}
function obShowStep(n){
  obStep = Math.max(0, Math.min(2, n));
  document.querySelectorAll(".ob-pane").forEach(p => p.classList.toggle("is-on", +p.dataset.pane === obStep));
  document.querySelectorAll(".ob-step").forEach(s => s.classList.toggle("is-on", +s.dataset.step === obStep));
  $("obPrev").hidden = obStep === 0;
  $("obNext").textContent = obStep === 2 ? "Vào bảng" : "Tiếp tục";
  $("obErr").textContent = "";
  if (obStep === 2) renderObSummary();
}
function renderObSummary(){
  const p = (me && me.prefs) || {};
  const tfLabel = tfName(Number(obChoice.tf));
  const themeLabel = (THEME_OPTS.find(x => x[0] === obChoice.theme) || [, obChoice.theme])[1];
  const rows = [
    ["Tên", $("obName").value.trim() || "—"],
    ["Email", $("obEmail").value.trim() || "—"],
    ["Khung giờ mặc định", tfLabel],
    ["Chốt lời (TP)", "3 mức gợi ý — tự chọn khi vào lệnh"],
    ["Giao diện", themeLabel],
    ["Thông báo tín hiệu", $("obNotif").checked ? "Bật" : "Tắt"],
  ];
  $("obSummary").innerHTML = rows.map(([k, v]) =>
    `<div class="ob-sum-row"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("");
}
function obOpen(mode){
  // mode = "first" (lần đầu) | "edit" (mở lại từ nút Cài đặt)
  const p = (me && me.prefs) || {};
  const u = (me && me.user) || {};
  $("obName").value = u.name || "";
  $("obEmail").value = u.email || "";
  obChoice = {
    tf: String(p.main_tf || selected || 5),
    theme: p.theme || "auto"
  };
  $("obNotif").checked = p.notif !== "0" && p.notif !== false;
  // Chỉ cho chọn khung mà bot đang chạy (nếu biết); nếu chưa biết thì cho tất cả.
  const running = (state && state.config && state.config.timeframes) || [];
  const tfOpts = running.length
    ? running.map(t => [String(t), tfName(t)])
    : TF_OPTS.map(t => [String(t), tfName(t)]);
  if (!tfOpts.some(o => o[0] === obChoice.tf)) obChoice.tf = tfOpts[0] ? tfOpts[0][0] : "5";
  chipGroup($("obTfs"), tfOpts, obChoice.tf, v => obChoice.tf = v);
  chipGroup($("obThemes"), THEME_OPTS, obChoice.theme, v => obChoice.theme = v);
  $("obSkip").hidden = mode !== "first";
  $("obTitle").textContent = mode === "first" ? "Chào mừng tới bảng Supertrend" : "Cài đặt";
  $("obSub").textContent = mode === "first"
    ? "Cài đặt nhanh 3 bước để bắt đầu theo dõi VN30F1M."
    : "Cập nhật tài khoản và tuỳ chọn của bạn.";
  $("obScrim").hidden = false;
  obShowStep(0);
  setTimeout(() => $("obName").focus(), 60);
}
function obClose(){
  $("obScrim").hidden = true;
}
async function obSave(){
  const name = $("obName").value.trim();
  if (!name){
    obShowStep(0);                       // quay lại bước 1
    $("obErr").textContent = "Vui lòng nhập tên của bạn.";   // sau obShowStep vì hàm đó xoá thông báo
    $("obName").focus();
    return;
  }
  $("obErr").textContent = "";
  const prefs = {
    main_tf: obChoice.tf,
    theme: obChoice.theme,
    notif: $("obNotif").checked ? "1" : "0"
  };
  $("obNext").disabled = true;
  try {
    const res = await apiPost("/api/onboard", {name, email: $("obEmail").value.trim(), prefs});
    me = {user: res.user, prefs: res.prefs};
    try { localStorage.setItem(OB_KEY, "1"); } catch (e) {}
    applyPrefs();
    obClose();
    render();
  } catch (e) {
    $("obErr").textContent = "Không lưu được: " + e.message;
  } finally {
    $("obNext").disabled = false;
  }
}

/* ---------- gắn sự kiện onboarding ---------- */
on("obNext", "click", () => { if (obStep === 2) obSave(); else obShowStep(obStep + 1); });
on("obPrev", "click", () => obShowStep(obStep - 1));
on("obSkip", "click", () => {
  try { localStorage.setItem(OB_KEY, "1"); } catch (e) {}
  obClose();
});
on("setBtn", "click", () => obOpen("edit"));
document.querySelectorAll(".ob-step").forEach(s => s.addEventListener("click", () => obShowStep(+s.dataset.step)));
document.addEventListener("keydown", e => {
  const scrim = $("obScrim");
  if (e.key === "Escape" && scrim && !scrim.hidden) obClose();
});

/* ---------- nhật ký lệnh của tôi ---------- */
async function loadJournal(){
  let data = null;
  try { data = await apiGet("/api/journal"); } catch (e) { return; }
  const rows = (data && data.rows) || [];
  const elEmpty = $("jrEmpty"), elWrap = $("jrWrap"), elCount = $("jrCount"), elRows = $("jrRows");
  if (!elRows) return;                       // trang không có nhật ký -> bỏ qua
  if (elEmpty) elEmpty.hidden = rows.length > 0;
  if (elWrap) elWrap.hidden = rows.length === 0;
  if (elCount) elCount.textContent = rows.length ? `${rows.length} lệnh` : "";
  elRows.innerHTML = rows.map(r => `<tr>
    <td>${esc(r.opened_at)}</td>
    <td><span class="badge ${r.side === "LONG" ? "badge-up" : "badge-down"}">${r.side === "LONG" ? "Long" : "Short"}</span></td>
    <td class="r">${fmt(r.entry)}</td><td class="r">${fmt(r.exit)}</td>
    <td class="r ${r.points >= 0 ? "up" : "down"}">${r.points == null ? "–" : (r.points >= 0 ? "+" : "") + fmt(r.points)}</td>
    <td>${esc(r.note || "")}</td>
    <td><button class="btn btn-ghost btn-sm" data-del="${r.id}" title="Xoá lệnh này">✕</button></td>
  </tr>`).join("");
  elRows.querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
    try {
      await apiPost("/api/journal/delete", {id: b.dataset.del});
      loadJournal();
    } catch (e) { /* bỏ qua */ }
  }));
}
on("jrAdd", "click", () => {
  const f = $("jrForm");
  if (!f) return;
  f.hidden = !f.hidden;
  if (!f.hidden) { const o = $("jrOpen"); if (o) o.focus(); }
});
on("jrCancel", "click", () => {
  const f = $("jrForm"), m = $("jrMsg");
  if (f) f.hidden = true;
  if (m) m.textContent = "";
});
on("jrForm", "submit", async e => {
  e.preventDefault();
  const msg = $("jrMsg");
  if (msg) { msg.className = "card-s"; msg.textContent = "Đang lưu..."; }
  try {
    await apiPost("/api/journal", {
      opened_at: $("jrOpen").value.trim(),
      side: $("jrSide").value,
      entry: $("jrEntry").value,
      exit: $("jrExit").value,
      points: $("jrPoints").value,
      note: $("jrNote").value.trim()
    });
    if (msg) { msg.className = "card-s ok"; msg.textContent = "Đã lưu."; }
    $("jrForm").reset();
    await loadJournal();
    setTimeout(() => { const f = $("jrForm"); if (f) f.hidden = true; if (msg) msg.textContent = ""; }, 1200);
  } catch (err) {
    if (msg) { msg.className = "card-s err"; msg.textContent = "Lỗi: " + err.message; }
  }
});
loadJournal();

/* ---------- khởi động: nạp user, rồi mở onboarding nếu lần đầu ---------- */
async function initUser(){
  await loadMe();
  if (!$("obScrim")) return;            // trang không có onboarding -> bỏ qua
  let done = false;
  try { done = !!localStorage.getItem(OB_KEY); } catch (e) {}
  const onboarded = (me && me.user && me.user.onboarded_at);
  if (!done && !onboarded){
    // Chờ có state để biết bot đang chạy khung nào rồi mới mở (chip khung giờ đúng).
    for (let i = 0; i < 20 && !state; i++) await new Promise(r => setTimeout(r, 300));
    obOpen("first");
  }
}

initUser();
// Chỉ chạy vòng poll + chart khi trang có dashboard (index.html)
if ($("chart")) { tick(); setInterval(tick, 3000); }

/* ---------- Server-Sent Events: đẩy tín hiệu realtime ---------- */
/* Polling 3s vẫn chạy làm dự phòng; SSE giúp có tín hiệu NGAY khi phát sinh. */
(function initStream(){
  if (typeof EventSource === "undefined") return;
  let es = null;
  let retry = 1000;

  function connect(){
    try { if (es) es.close(); } catch (e) {}
    es = new EventSource("/api/stream");

    es.addEventListener("signal", (ev) => {
      try {
        const evt = JSON.parse(ev.data);
        // Nét giá + nến mới có thể đã thay đổi -> nạp lại state
        if (evt && evt.type) tick();
      } catch (e) {}
    });

    es.addEventListener("pre", (ev) => {
      try {
        const pre = JSON.parse(ev.data);
        if (typeof renderPre === "function") renderPre(pre);
      } catch (e) {}
    });

    es.addEventListener("ping", () => { retry = 1000; });

    es.onerror = () => {
      try { es.close(); } catch (e) {}
      // Tự thử lại với backoff (tối đa 30s)
      setTimeout(connect, retry);
      retry = Math.min(retry * 2, 30000);
    };
  }
  connect();
})();
