# Design System Rules — VN30F1M Supertrend Bot

> Rules doc cho AI agent (Claude Code / Cursor / Codex) khi đồng bộ thiết kế giữa **Figma** và **codebase**.
> Nguồn sự thật (source of truth): `web/styles.css` (token) + `web/index.html` (cấu trúc) + `web/app.js` (hành vi).
> File Figma tham chiếu: `ed1Vc1JFG7JW5MCayy2wqR` — Collections: `Tokens / Light`, `Tokens / Dark`, `Semantic / Light`, `Semantic / Dark`.

---

## 0. Quick facts

| Mục | Giá trị |
|---|---|
| Stack | Vanilla JS + CSS thuần, **không** React/Vue/build step/bundler |
| Component lib | shadcn/ui (new-york) — được **port tay** sang CSS, không phải package npm |
| Animation lib | MagicUI (@magicui registry) — keyframes copy nguyên văn |
| Chart | TradingView `LightweightCharts` v4 — file `web/lightweight-charts.standalone.production.js`, serve qua alias `/chartlib.js` |
| Font | `Be Vietnam Pro` (UI) + `JetBrains Mono` (số/chữ monospace) — qua Google Fonts |
| Server | `http.server.ThreadingHTTPServer` trong `src/vn30_supertrend_bot.py`, serve static `web/` |
| Token format | CSS custom properties, màu dùng `oklch()` |
| Theme | `.dark` class trên `<html>`, khai báo song song trong `:root` và `.dark` |

**Quy mô hiện tại:** `styles.css` ~1100 dòng · `app.js` ~850 dòng · `index.html` ~280 dòng · `landing.html` ~567 dòng.

---

## 1. Token Definitions

### 1.1 Nơi định nghĩa

**Toàn bộ token nằm trong một file duy nhất:** `web/styles.css`, phần `1. TOKENS` (dòng ~11–172).

Cấu trúc:

```css
:root {
  /* shadcn core */
  --background: oklch(1 0 0);
  --foreground: oklch(0.145 0 0);
  /* ... card, popover, primary, secondary, muted, accent, destructive, border, input, ring ... */
  --radius: 0.75rem;
  --radius-sm: 0.5rem;
  --radius-xs: 0.375rem;

  /* semantic trading */
  --up: oklch(0.596 0.145 163.2);
  --up-soft: oklch(0.94 0.05 163.2);
  --up-line: oklch(0.80 0.09 163.2);
  --down: oklch(0.577 0.245 27.325);
  /* ... warn, info ... */
  --chart-grid: oklch(0.96 0 0);
  --surface-2: oklch(0.985 0 0);

  /* elevation */
  --shadow-card: 0 1px 2px 0 oklch(0 0 0 / .04), ...;
  --shadow-pop: 0 4px 12px -2px oklch(0 0 0 / .10), ...;

  color-scheme: light;
}

.dark { /* cùng tên token, giá trị khác */ color-scheme: dark; }
```

### 1.2 Format & quy tắc bắt buộc

1. **Tất cả token là CSS custom property** (`--kebab-case`). Không có file JSON token riêng, không có build step sinh CSS.
2. **Màu = `oklch(L C H)`**. Luật đặc biệt: `H` của token semantic được **cố định theo hue** để up/down/warn/info nhất quán giữa light và dark:
   - `--up`: hue `163.2` (light) / `162.5` (dark)
   - `--down`: hue `27.325` (light) / `25` (dark)
   - `--warn`: hue `70` / `75`
   - `--info`: hue `250`
   Khi sửa token trong Figma, **giữ nguyên hue** — chỉ đổi L/C.
3. **Ba tầng của mỗi màu semantic:**
   | Hậu tố | Vai trò | Dùng ở đâu |
   |---|---|---|
   | (không) | màu chữ / stroke chính | text, icon, line chart |
   | `-soft` | nền nhạt (badge, alert) | `background` |
   | `-line` | viền nhạt | `border-color` |
   Khi thêm token mới, **luôn khai báo đủ 3 tầng** cho light và dark.
4. **Elevation chỉ có 2 mức**: `--shadow-card` (mặc định cho mọi `.card`) và `--shadow-pop` (hover / overlay / popover). Không có shadow tầng 3.
5. **Radius chỉ có 3 mức**: `--radius` (0.75rem, card), `--radius-sm` (0.5rem, button/badge/input), `--radius-xs` (0.375rem, badge nhỏ/chip). Mọi `border-radius` mới **phải** lấy từ 1 trong 3 token này — không hardcode px.
6. **`color-mix()` là cách duy nhất để tạo biến thể màu.** Ví dụ chuẩn trong repo:
   ```css
   .badge-up { background: var(--up-soft); color: var(--up);
               border-color: color-mix(in oklch, var(--up) 25%, transparent); }
   .btn:hover { background: color-mix(in oklch, var(--primary) 88%, var(--foreground)); }
   ```
   Không hardcode màu hex trong component.

### 1.3 Token transformation

Không có hệ thống transform token tự động. Thay vào đó:
- **Fallback trình duyệt cũ** bằng `@supports not (color: oklch(1 0 0))` (dòng ~105): khai báo lại **toàn bộ** token dạng hex trong `:root` và `.dark`. **Bắt buộc:** khi thêm token mới phải thêm cả 2 bản (oklch + hex fallback), nếu không token sẽ vô dụng trên trình duyệt cũ.
- **Dark mode** không dùng `prefers-color-scheme` — dùng class `.dark` do JS toggle, và khai báo thủ công song song.

### 1.4 Bảng token đầy đủ (quick reference)

**Shadcn core (giống hệt new-york, chỉ đổi `--primary`):**
`--background` `--foreground` `--card` `--card-foreground` `--popover` `--popover-foreground` `--primary` `--primary-foreground` `--secondary` `--secondary-foreground` `--muted` `--muted-foreground` `--accent` `--accent-foreground` `--destructive` `--destructive-foreground` `--border` `--input` `--ring`

**Semantic trading:** `--up` `--up-soft` `--up-line` `--down` `--down-soft` `--down-line` `--warn` `--warn-soft` `--warn-line` `--info` `--info-soft` `--info-line`

**Khác:** `--chart-grid` `--surface-2` `--radius` `--radius-sm` `--radius-xs` `--shadow-card` `--shadow-pop` `--hairline` `--focus-ring` `--row-hover` `--row-active`

> `--hairline` / `--focus-ring` / `--row-hover` / `--row-active` **chỉ có trong `:root`** (dùng `color-mix` với
> `--foreground`/`--info` nên tự thích ứng sáng/tối) — không cần khai báo lại trong `.dark` hay hex fallback.

### 1.5 Quy tắc tương phản (WCAG) — bắt buộc

| Yêu cầu | Mức tối thiểu | Dùng cho |
|---|---|---|
| Chữ thường | 4.5:1 (AA) | mọi text trên nền |
| Chữ lớn ≥ 18.66px bold / ≥ 24px | 3:1 (AA) | tiêu đề, số lớn |
| Badge nền đậm + chữ sáng | **≥ 4.5:1** | `.badge-*-solid` |

Cách đo nhanh trong DevTools: chọn element → mở Contrast issue (Chrome: `Ctrl+Shift+E`).

**Cặp màu đã kiểm chứng:**

| Cặp | Light | Dark |
|---|---|---|
| `.badge-down-solid` (nền `--down` / chữ trắng) | ~5.9:1 ✅ | ~7:1 ✅ |
| `.badge-up-solid` (nền `--up` / chữ đen) | ~6.2:1 ✅ | ~9:1 ✅ |
| `.badge-down` mềm (nền `--down-soft` / chữ `--down`) | ~5.2:1 ✅ | **~2.4:1 ❌** |
| `.badge-up` mềm (nền `--up-soft` / chữ `--up`) | ~4.6:1 ✅ | **~3.1:1 ❌** |

> ⚠️ **Badge mềm KHÔNG dùng cho tín hiệu chính ở dark mode.**
> Dùng `.badge-*-solid` cho marquee giá và badge trạng thái khung giờ.

---

## 2. Component Library

### 2.1 Nơi định nghĩa

`web/styles.css` phần `3. SHADCN COMPONENTS` (dòng ~203–452). Không có React component, không có file component riêng — mỗi component là **một class + một block HTML**.

| Component | Class chính | Variant |
|---|---|---|
| Card | `.card` + `.card-h` `.card-t` `.card-s` | — |
| Badge | `.badge` | `default` `secondary` `outline` `destructive` `up` `down` `warn` `info` `mute` |
| Badge solid | `.badge-up-solid` `.badge-down-solid` `.badge-warn-solid` | **nền đậm + chữ sáng** — dùng cho tín hiệu nổi bật |
| Button | `.btn` | `outline` `secondary` `ghost` `accent` + size `btn-sm` `btn-icon` |
| Alert | `.alert` | `alert-danger` `alert-warn` `alert-info` + `.alert-body` `.alert-title` |
| Empty state | `.empty` `.empty-icon` `.empty-t` `.empty-d` | — |
| Skeleton | `.skeleton` `.skel-row` `.skel-line` | modifier `w70` `w45` |
| Spinner | `.spinner` | — |
| Tooltip | `.tip-overlay` (fixed, do JS quản lý) | — |
| Status pill | `.status-pill` + `.is-ok` `.is-wait` `.is-error` | — |
| Timeframe card | `.tf` + `.tf-head` `.tf-body` `.tf-name` `.tf-sub` | `.ref` (khung tham chiếu) |
| Supertrend ladder | `.st-ladder` + `.st-row` `.st-k` `.st-v` `.st-d` `.st-ar` | `.up` `.down` |

### 2.1.1 Quy tắc chọn badge (quan trọng — dễ sai)

Có **2 hệ badge** với mức tương phản khác nhau. Chọn đúng theo ngữ cảnh:

| | `.badge-up` / `.badge-down` (mềm) | `.badge-up-solid` / `.badge-down-solid` |
|---|---|---|
| Nền | `--up-soft` / `--down-soft` (nhạt) | `--up` / `--down` (đậm, = màu chữ) |
| Chữ | `--up` / `--down` | `oklch(0.985 0 0)` (trắng) hoặc `oklch(0.145 0 0)` (đen, cho màu sáng) |
| Tương phản | ~5:1 (light) — **~2.4:1 ở dark** ⚠️ | ~7:1 cả 2 theme ✅ |
| Dùng cho | bảng, thẻ phụ, chỉ báo phụ | **tín hiệu chính**: marquee giá, badge trạng thái khung giờ |

> ⚠️ **Lỗi thường gặp:** dùng `.badge-down` (mềm) cho tín hiệu "Giảm" ở dark mode →
> chữ đỏ trên nền đỏ tối → gần như không đọc được. **Tín hiệu luôn dùng bản `-solid`.**

### 2.2 Component architecture

Quy ước bắt buộc khi viết component mới:

```css
/* Pattern chuẩn — copy cấu trúc này */
.my-comp {
  background: var(--card);
  color: var(--card-foreground);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow-card);
}
```

- **BEM-ish**: `.block__element` không dùng; thực tế dùng dạng phẳng `.card`, `.card-h`, `.card-t`, `.badge-up`, `.btn-outline`. Hậu tố `-` phân cách modifier.
- **Variant = class riêng**, không dùng modifier argument trong CSS.
- **Không có design system component nào trong Figma tương ứng trực tiếp** — component Figma được dựng từ token, nên khi export phải map class → token, không copy pixel.

### 2.3 Component documentation / storybook

**Không có storybook, không có docs component riêng.** Tài liệu duy nhất là:
- Header comment của `web/styles.css` (mục 1–7 liệt kê từng nhóm).
- `README.md` (mục "Design System").
- File này (`docs/DESIGN_SYSTEM_RULES.md`).

Khi thêm component mới → **bắt buộc** cập nhật cả 3 nơi.

---

## 3. Frameworks & Libraries

### 3.1 UI framework

**Không có framework.** Đây là vanilla JS + CSS thuần, load trực tiếp bằng `<script>` / `<link>`. Không có npm, không có `package.json`, không có node_modules, không có bước build.

```html
<link rel="stylesheet" href="/styles.css?v=20261201c">
<script src="/chartlib.js?v=20261130c"></script>
```

> **Quy tắc cache-bust:** mọi asset server (`/styles.css`, `/app.js`, `/chartlib.js`) có query `?v=YYYYMMDDxx`. Khi sửa file, **phải bump version** để trình duyệt không dùng cache cũ.

### 3.2 Styling libraries

| Lib | Vai trò | Cách dùng thực tế |
|---|---|---|
| shadcn/ui (new-york) | Nguồn token + component anatomy | **Port tay**: class `.btn`/`.card`/`.badge` được viết lại trong `styles.css`, không cài npm |
| MagicUI | Nguồn keyframe animation | Copy **nguyên văn** `@keyframes` vào phần `4. MAGICUI ANIMATIONS` |

### 3.3 Build system

**Không có.** Không bundler, không transpiler, không TypeScript. `src/vn30_supertrend_bot.py` serve file tĩnh thẳng từ `web/`.

Hệ quả thực tế:
- Không thể import CSS/JS từ `node_modules` — mọi thứ phải inline hoặc copy vào `web/`.
- Icon là **inline SVG** trong HTML/JS, không phải icon font, không phải sprite sheet.

---

## 4. Asset Management

### 4.1 Nơi lưu

```
web/
  index.html      # markup + inline SVG icons
  app.js          # logic + inline SVG icons sinh động
  styles.css      # tokens + components + animations
  lightweight-charts.standalone.production.js   # vendored LightweightCharts v4
```

- **Không có thư mục `assets/`, `images/`, `icons/`.**
- **Logo/brand mark**: `web/logo.svg` (đầy đủ) + `web/favicon.svg` (rút gọn), load bằng `<img src="/logo.svg?v=...">`.
- **Chart library**: đã vendor cục bộ — cố ý **không** dùng CDN (bot chạy offline/local).
  ⚠️ **Tên file trên đĩa ≠ URL trong HTML.** File thật là `lightweight-charts.standalone.production.js`,
  nhưng `index.html` gọi `/chartlib.js` — đây là **alias do server khai báo** trong `src/vn30_supertrend_bot.py`:
  ```python
  elif u.path == "/chartlib.js":
      body = (ROOT / "web" / "lightweight-charts.standalone.production.js").read_bytes()
      ctype = "application/javascript; charset=utf-8"
  ```
  → Đổi tên file thật phải sửa **cả** alias trong Python, nếu không biểu đồ sẽ trống
  (JS 404 → `typeof LightweightCharts === "undefined"` → fallback `.empty` "Không tải được thư viện biểu đồ").

### 4.2 Kỹ thuật tối ưu

- Icon SVG dùng `stroke="currentColor"`, `stroke-width="2.2"`, `stroke-linecap="round"`, `stroke-linejoin="round"`, `viewBox="0 0 24 24"`.
  → **Mọi icon mới phải dùng đúng viewBox `0 0 24 24`** để scale nhất quán; kích thước do CSS đặt (`.btn svg { width:15px; height:15px }`).
- Font: Google Fonts với `preconnect` + `display=swap` (hiện tại dùng link không có `display` param → nên thêm).
- **Không có CDN config, không có image optimization pipeline.**

### 4.3 Brand mark hiện tại

**Logo custom:** `web/logo.svg` (đầy đủ) + `web/favicon.svg` (rút gọn).
Dùng lại ở header bảng điều khiển (`<a class="brand-mark">` bọc `<img>`) và ở trang landing.

> ⚠️ **SVG asset KHÔNG được dùng `oklch()`.** SVG là XML, `stop-color`/`fill` được parse theo
> CSS Color 4 trong attribute presentation nhưng `oklch()` chưa được hỗ trợ rộng rãi → trình duyệt
> **render SVG rỗng** (ảnh `naturalWidth = 0`). Phải dùng **hex/rgb** trong file `.svg`.
> Đây là lý do logo dùng `#2fbf8f → #4b8fe3 → #8b5cf6` thay vì token `oklch()`.
> Màu trong SVG cũng **không kế thừa token CSS** — SVG là asset độc lập, phải hardcode.

**Logo hiện tại — "Vương miện" (King of the Market):**

```svg
<!-- web/logo.svg — nguyên bản xem file; tóm tắt cấu trúc -->
<svg viewBox="0 0 64 64">
  <defs>
    <!-- gradient nền tối + viền kim + ánh sáng xanh dương -->
    <linearGradient id="bg" ...>
    <linearGradient id="gold" x1="0" y1="0" x2="0" y2="1">  <!-- 5 chặng vàng kim -->
    <linearGradient id="band" ...>                      <!-- xanh ngọc → xanh dương -->
  </defs>
  <rect rx="14" fill="url(#bg)" stroke="url(#gold)"/>
  <path d="...dải ribbon Supertrend chạy liền mạch phía sau vương miện..." fill="url(#band)"/>
  <path d="...vương miện 5 đỉnh..." fill="url(#gold)"/>
  <circle cx="32" cy="14" r="3" fill="#ff6b9d"/>          <!-- ngọc hồng đỉnh cao nhất -->
  <circle cx="18" cy="20" r="2.4" fill="#7dd3fc"/>        <!-- ngọc cyan -->
  <circle cx="46" cy="20" r="2.4" fill="#7dd3fc"/>
</svg>
```

Dùng trong header dashboard:

```html
<a class="brand-mark" href="/landing.html" title="Về trang giới thiệu" aria-label="Về trang giới thiệu">
  <img src="/logo.svg?v=20261205a" alt="" width="40" height="40" aria-hidden="true">
</a>
```

> `.brand-mark` **không** viền kép — logo đã có viền kim sẵn trong file SVG.
> Chỉ set `box-shadow: var(--shadow-card)` + hover nâng lên.

### 4.4 Landing page

`web/landing.html` — trang mở đầu/giới thiệu (hero, tính năng, hướng dẫn, chiến lược, CTA).

**Quy tắc riêng của landing:**
- **Không khai báo token mới.** Mọi màu/size đều lấy từ token có sẵn của `styles.css`.
- CSS riêng của landing nằm **trong thẻ `<style>` ngay trong `landing.html`** (không tách file riêng),
  vì landing chỉ có 1 trang và không cần chia sẻ.
- Load `/styles.css` **trước** `<style>` riêng để token sẵn sàng.
- Theme toggle dùng **chung key `localStorage` với dashboard** (`vn30-theme`).

---

## 5. Icon System

### 5.1 Nơi lưu

Icon **không có file riêng** — inline SVG trực tiếp:
- `web/index.html`: ~11 icon (header, card header, table).
- `web/app.js`: ~14 icon (sinh động theo trạng thái: up/down arrow, status dot, journal row action).

### 5.2 Cách import & dùng

```html
<!-- Pattern chuẩn — KHÔNG dùng <img>, KHÔNG dùng icon font -->
<button class="btn btn-icon btn-sm" title="Đổi giao diện" aria-label="Đổi giao diện">
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"
       stroke-linecap="round" stroke-linejoin="round">
    <path d="..."/>
  </svg>
</button>
```

Quy tắc:
1. `viewBox="0 0 24 24"` **bắt buộc**.
2. `fill="none" stroke="currentColor"` cho icon line; `fill="currentColor"` cho icon solid.
3. `stroke-width="2.2"` (khớp `.brand-mark svg` và các icon khác).
4. Kích thước **luôn** do CSS kiểm soát (`.btn svg`, `.card-t svg`, `.badge svg`, `.alert svg`).
5. **Luôn có `aria-label` hoặc `title`** nếu icon mang ý nghĩa; icon trang trí thì `aria-hidden="true"`.
6. Icon có màu sắc → dùng class semantic (`.up` / `.down` / `.warn` / `.info`), không set màu inline.

### 5.3 Naming convention

Không có convention tên file (vì không có file). Quy ước **nội dung**:
- SVG path lấy từ **lucide** (bộ icon shadcn dùng mặc định) — stroke 2, viewBox 24.
- Icon mang ý nghĩa nghiệp vụ trading: mũi tên lên/xuống, flame (nóng), snowflake (lạnh), bell (thông báo), target (mục tiêu).

---

## 6. Styling Approach

### 6.1 Methodology

**Global CSS thuần, không CSS Modules / Styled Components / Tailwind runtime.**

- 1 file: `web/styles.css` (~980 dòng), tổ chức theo **section đánh số** bằng comment banner:
  ```
  1. TOKENS          2. BASE          3. SHADCN COMPONENTS
  4. MAGICUI ANIMATIONS   5. LAYOUT     6. RESPONSIVE
  7. ONBOARDING
  ```
- **Cascade dựa trên thứ tự nguồn.** Không có `@layer`. Khi thêm rule mới, đặt đúng section và giữ nguyên thứ tự.

### 6.2 Global styles

Phần `2. BASE` (dòng ~176–201) định nghĩa reset + typography + scrollbar:

```css
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Be Vietnam Pro", system-ui, -apple-system, "Segoe UI", sans-serif;
  font-size: 14px; line-height: 1.5;
  font-variant-numeric: tabular-nums;      /* số luôn thẳng hàng trong bảng */
  -webkit-font-smoothing: antialiased;
}
.mono { font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace; }
:focus-visible { outline: 2px solid var(--ring); outline-offset: 2px; border-radius: 4px; }
```

Quy tắc:
- **Base font-size = 14px.** Mọi size trong component tính theo `rem`/`px` tương đối so với 14px.
- **`.mono`** áp dụng cho: `.price`, số trong bảng, `.stats` value. Bắt buộc vì trading cần số thẳng cột.
- **Focus ring** luôn dùng `var(--ring)` — không bao giờ `outline: none` mà không thay thế.
- Scrollbar custom (webkit) dùng `--border` + border-radius 99px.

### 6.3 Responsive

Phần `7. RESPONSIVE`, breakpoint **duy nhất**: `@media (max-width: 720px)`.
Đặt **cuối file** để override được mọi section phía trên.

```css
@media (max-width: 720px) {
  .wrap { padding: 12px 12px 32px; }
  .top { padding: 12px; gap: 10px 14px; }
  .price { font-size: 30px; }
  .tfs { grid-template-columns: 1fr; gap: 10px; }
  .main { grid-template-columns: minmax(0, 1fr); }
  #chart { height: 320px; }
  .btn { flex: 1; }
  .ob-panel { border-radius: 0; border: 0; height: 100%; }
}
```

Quy tắc:
- **Chỉ 1 breakpoint.** Không thêm breakpoint mới — mọi layout tự co giãn bằng `auto-fit`/`minmax`/`flex-wrap`.
- Grid dùng `repeat(auto-fit, minmax(268px, 1fr))` (thẻ khung giờ), `minmax(0, 1fr)` (tránh overflow do min-content).
- **Mobile: overlay onboarding trở thành full-screen** (`border-radius: 0; height: 100%`).

### 6.4 Header trên mobile — nút icon-only

Ở 390px, nhóm nút header không đủ chỗ cho icon + chữ → chữ bị tràn ra ngoài nền nút.
Cách xử lý: **ẩn chữ, giữ icon**, mọi nút đã có `aria-label` sẵn nên vẫn truy cập được.

```css
@media (max-width: 720px) {
  .top-right .btn { flex: 0 0 auto; }        /* KHÔNG dùng flex:1 → bóp chữ */
  .top-right .btn span { display: none; }
  #jumpBtn, #jumpBt, #themeBtn, #notifBtn { padding: 0; width: 30px; flex: none; }
  #themeBtn:focus-visible, #notifBtn:focus-visible { border-radius: 50%; }
}
```

> ⚠️ **`flex: 1` trên nhóm nút là nguyên nhân kinh điển của chữ bị cắt ở mobile.**
> Nếu thêm nút mới vào `.top-right`, **phải** thêm rule icon-only tương ứng trong media query.

---

## 7. Project Structure

```
bot/
├── src/
│   ├── vn30_supertrend_bot.py   # HTTP server + API + strategy engine
│   └── user_store.py            # SQLite: users / preferences / trade_journal
├── web/
│   ├── index.html               # markup bảng điều khiển, inline SVG icons
│   ├── landing.html             # trang mở đầu / giới thiệu (CSS riêng trong thẻ <style>)
│   ├── styles.css               # ALL tokens + components + animations
│   ├── app.js                   # polling, chart, backtest, journal, onboarding
│   ├── lightweight-charts.standalone.production.js  # vendored LightweightCharts v4
│   ├── logo.svg                 # custom brand logo "Vương miện"
│   └── favicon.svg              # brand mark rút gọn
├── data/
│   ├── user.db                  # SQLite user store
│   └── vn30f1m_fireant_live.csv # live data
├── docs/
│   └── DESIGN_SYSTEM_RULES.md   # ← file này
└── README.md
```

### 7.0 Thứ tự section trong `styles.css`

Cascade dựa trên **thứ tự nguồn** (không có `@layer`), nên thứ tự file có ý nghĩa:

| # | Section | Nội dung |
|---|---|---|
| 1 | `TOKENS` | `:root` + `.dark` + hex fallback |
| 2 | `BASE` | reset, typography, scrollbar, focus ring |
| 3 | `SHADCN COMPONENTS` | card, badge, button, alert, input, tooltip, table |
| 4 | `MAGICUI ANIMATIONS` | `@keyframes` copy từ registry |
| 5 | `LAYOUT` | header, thẻ khung giờ, ladder, chart, backtest |
| 6 | `ONBOARDING` | overlay 3 bước |
| 7 | `RESPONSIVE` | `@media (max-width: 720px)` — **đặt cuối file** |

> ⚠️ `RESPONSIVE` phải ở **cuối** để override được section 1–6.
> Nếu thêm section mới, đánh số lại banner cho khớp thứ tự thực tế.

### 7.1 Pattern feature organization

Không có `features/` folder. Phân bố trách nhiệm:

| Lớp | File | Trách nhiệm |
|---|---|---|
| Backend | `src/vn30_supertrend_bot.py` | `DashHandler` (static + API), `do_GET`/`do_POST` routes, engine |
| Storage | `src/user_store.py` | schema, CRUD cho users/preferences/trade_journal |
| Markup | `web/index.html` | cấu trúc DOM, id hook cho JS |
| Markup (landing) | `web/landing.html` | trang giới thiệu: hero, feature grid, steps, chiến lược, CTA |
| Style | `web/styles.css` | tokens → base → components → animations → layout → responsive → onboarding |
| Behavior | `web/app.js` | `tick()` poll mỗi 3s, `drawChart()`, backtest, journal, onboarding, theme |

### 7.2 API contract (design liên quan)

| Endpoint | Method | Dùng cho |
|---|---|---|
| `/api/state` | GET | state bot + candles theo timeframe |
| `/api/bt` | GET | chạy backtest |
| `/api/me` | GET | user + preferences (fallback localStorage) |
| `/api/prefs` | POST | lưu prefs (theme, timeframe, notify) |
| `/api/journal` | GET/POST | nhật ký lệnh |
| `/api/journal/delete` | POST | xoá 1 entry |
| `/api/onboard` | POST | đánh dấu đã onboarding |

---

## 8. Quy tắc đồng bộ Figma ⇄ Code (bắt buộc)

### 8.1 Quy trình design → code

1. **Đọc Figma trước khi code.** Dùng `get_design_context` (bắt buộc load skill `figma-design-to-code`) + `get_screenshot` làm visual target.
2. **Không copy pixel từ Figma.** Map về token đã có:
   - Màu → `--token` tương ứng. Nếu Figma có màu mới → **thêm token** ở cả `:root`, `.dark`, và hex fallback.
   - Border radius → 1 trong `--radius` / `--radius-sm` / `--radius-xs`.
   - Shadow → `--shadow-card` hoặc `--shadow-pop`.
   - Spacing → nhịp 4px (`4 8 12 16 20 24`).
3. **Reuse component sẵn có** trước khi tạo mới (`.card`, `.btn`, `.badge`, `.alert`...).
4. **Asset phải download về `web/`** — không để URL Figma tạm trong code.
5. **Cập nhật version query** `/styles.css?v=...` sau khi sửa.

### 8.2 Quy trình code → Figma

1. Tạo/sửa node trong file `ed1Vc1JFG7JW5MCayy2wqR`.
2. **Set fill bằng token**, không bằng mã màu thô — dùng **variable** (`Tokens / Light`, `Tokens / Dark`) + **mode** tương ứng theme.
3. Tên layer theo tên class CSS để map 1–1: `card`, `card-h`, `btn`, `btn-outline`, `badge-up`…
4. Với animation (MagicUI), dùng `get_motion_context` để dựng keyframe khớp `@keyframes` trong `styles.css`.

### 8.3 Checklist trước khi commit

- [ ] Token mới đã khai báo ở `:root`, `.dark`, **và** hex fallback (`@supports not`)
- [ ] Không có màu hex/rgb hardcode ngoài token block
- [ ] `border-radius` chỉ dùng 3 token radius
- [ ] Shadow chỉ dùng `--shadow-card` / `--shadow-pop`
- [ ] Icon mới có `viewBox="0 0 24 24"`, `stroke="currentColor"`, kích thước do CSS set
- [ ] Focus-visible còn nguyên (không `outline:none` trần)
- [ ] Số/giá dùng class `.mono` hoặc `font-variant-numeric: tabular-nums`
- [ ] **Tín hiệu dùng badge `-solid`** (không dùng badge mềm ở dark mode)
- [ ] **Không có property khai báo trùng trong cùng 1 rule** (vd `margin-left` 2 lần)
- [ ] **Không có selector trùng** ngoài `@media` (`.dark`/`:root` 2 lần là chủ ý)
- [ ] Đã test ở ≤ 720px — **không nút nào bị tràn chữ** (`scrollWidth > clientWidth`)
- [ ] Đã bump `?v=` của file CSS/JS/SVG bị sửa
- [ ] `docs/DESIGN_SYSTEM_RULES.md` đã cập nhật nếu có component/token mới

### 8.4 Script tự kiểm tra drift

Chạy trước khi commit để bắt lỗi CSS thường gặp:

```powershell
# 1. Selector trùng (trừ .dark/:root — chủ ý khai báo 2 theme)
$lines = Get-Content web\styles.css
$sels = @{}
for ($i = 0; $i -lt $lines.Count; $i++) {
  $l = $lines[$i].Trim()
  if ($l -match '^[.#a-zA-Z\[:][^{}]*\{\s*$' -and $l -notmatch '^@') {
    $k = ($l -replace '\s+',' ').TrimEnd('{').Trim()
    if ($sels.ContainsKey($k)) { $sels[$k] = "$($sels[$k]), line $($i+1)" }
    else { $sels[$k] = "line $($i+1)" }
  }
}
$sels.GetEnumerator() | Where-Object { $_.Value -match ', line' } | ForEach-Object { "$($_.Name) -> $($_.Value)" }
```

Quy trình kiểm tra trực quan bắt buộc (Playwright / DevTools):

1. Load `/` và `/landing.html`
2. Bật `?v=` mới nhất (hard reload)
3. Chụp **light** + **dark**, **1600px** + **390px**
4. Kiểm tra: không lỗi console · không overflow ngang · không phần tử tràn chữ
5. Đo tương phản badge tín hiệu bằng DevTools Contrast checker

---

## 9. Ràng buộc đặc thù (gotchas)

1. **`oklch()` không parse được bởi LightweightCharts.** Đây là điểm dễ sai nhất.
   Trong `web/app.js`, hàm `chartColor()` rasterize token ra `rgb()` trước khi truyền vào chart:
   ```js
   const _c = document.createElement("canvas"); _c.width = _c.height = 1;
   const _x = _c.getContext("2d", { willReadFrequently: true });
   function chartColor(cssValue) {
     if (!cssValue) return "rgb(0,0,0)";
     try {
       _x.clearRect(0, 0, 1, 1);
       _x.fillStyle = "#000";
       _x.fillStyle = cssValue;          // canvas 1x1 chấp nhận oklch() native
       _x.fillRect(0, 0, 1, 1);
       const d = _x.getImageData(0, 0, 1, 1).data;
       return `rgb(${d[0]},${d[1]},${d[2]})`;
     } catch (e) { return "rgb(128,128,128)"; }
   }
   ```
   **Mọi màu đưa vào chart phải đi qua `chartColor()` / `tok()`.** Không truyền trực tiếp `var(--up)`.

   **`tok()` là wrapper có cache — dùng nó thay vì gọi `chartColor()` trực tiếp:**
   ```js
   const _ccache = new Map();
   function tok(name) {
     const key = name + "|" + (document.documentElement.classList.contains("dark") ? "d" : "l");
     if (_ccache.has(key)) return _ccache.get(key);
     const v = chartColor(getComputedStyle(document.documentElement).getPropertyValue(name).trim());
     _ccache.set(key, v);
     return v;
   }
   function clearTokCache() { _ccache.clear(); }
   ```
   ⚠️ **Cache phải được clear khi đổi theme** — `applyTheme()` gọi `clearTokCache()`,
   nếu quên thì chart giữ màu của theme cũ.

2. **`color-mix(in oklch, ...)` không hoạt động trên Safari < 16.4** — đã có fallback hex nhưng `color-mix` trong component không có fallback riêng. Chấp nhận hạn chế (target: Chrome/Edge hiện đại).

3. **`oklch()` KHÔNG dùng được trong file `.svg`.** SVG là XML; `fill`/`stop-color` là attribute presentation được parse theo CSS Color 4, nhưng `oklch()` chưa được hỗ trợ rộng rãi → trình duyệt **render SVG rỗng** (`img.naturalWidth === 0` nhưng `complete === true`, nên rất dễ tưởng đã load).
   → Mọi file `.svg` trong `web/` **phải dùng hex/rgb**.
   → SVG cũng **không kế thừa token CSS** (`var(--up)` không hoạt động trong attribute) nên màu phải hardcode trong file SVG.

4. **Tooltip phải là `position: fixed` ngoài container `overflow:auto`.** Header tooltip nằm trong `.scroll` sẽ bị clip. Pattern đã dùng: 1 element `.tip-overlay` duy nhất do JS quản lý, `bindTableTips()` gắn listener với guard `dataset.tipBound` để **không gắn trùng** (vì `tick()` chạy mỗi 3s).

5. **`all: unset` trên `.tf`** (button) — reset triệt để, phải khai báo lại display/flex/etc.

6. **Onboarding overlay chỉ hiện lần đầu** — cờ lưu ở SQLite (`preferences` key `onboarded`) **và** localStorage fallback. Nếu thêm bước mới vào onboarding, phải bump version của key để user cũ thấy lại flow.

7. **Không có `package.json`** → không import được package. Icon phải inline thủ công.

---

## 10. Tóm tắt cho agent

- Design system = **shadcn new-york token + MagicUI animation, port tay vào 1 file CSS**.
- Token là **CSS variables**, màu `oklch()`, mỗi màu semantic có **3 tầng** (`base`/`-soft`/`-line`) cho cả light lẫn dark.
- Component = **class phẳng** trong `styles.css`, không có file riêng, không có framework.
- Token mới → khai báo **3 chỗ**: `:root`, `.dark`, hex fallback.
- Icon = **inline SVG lucide**, viewBox `0 0 24 24`, `stroke="currentColor"`, size do CSS.
- Chart color = **luôn qua `tok()`** (cache theo theme) vì lightweight-charts không hiểu `oklch()`;
  nhớ `clearTokCache()` khi đổi theme.
- **File `.svg` phải dùng hex/rgb**, không dùng `oklch()` và không dùng `var()` — nếu không SVG sẽ render rỗng.
- **Tín hiệu luôn dùng badge `-solid`** — badge mềm ở dark mode chỉ đạt ~2.4:1 (dưới WCAG AA).
- Landing page (`web/landing.html`) **tái dùng token có sẵn**, không khai báo token mới; CSS riêng nằm trong thẻ `<style>` của chính nó.
- Responsive = **1 breakpoint duy nhất** `720px`, đặt **cuối file**; nút header chuyển **icon-only** ở mobile.
- **Thứ tự section trong `styles.css`:** 1 TOKENS → 2 BASE → 3 COMPONENTS → 4 MAGICUI → 5 LAYOUT → 6 ONBOARDING → 7 RESPONSIVE.
- Cache-bust = bump `?v=` sau mỗi lần sửa CSS/JS/SVG.
- Chart library trên đĩa là `lightweight-charts.standalone.production.js`, serve qua **alias `/chartlib.js`** — sửa tên phải sửa cả alias trong `src/vn30_supertrend_bot.py`.
