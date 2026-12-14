// =====================================================================
// Cloudflare Worker — reverse proxy cho bot VN30F1M Supertrend
//
// Mục đích: cho URL HTTPS cố định dạng https://<worker>.<account>.workers.dev
// trỏ về bot chạy trên Oracle Cloud Always Free (http://IP:8000),
// KHÔNG cần mua domain, KHÔNG cần mở port 80/443, KHÔNG cần SSL ở origin.
//
// Cài đặt:
//   1. Tạo Worker trong Cloudflare Dashboard, paste toàn bộ file này.
//   2. Sửa ORIGIN bên dưới thành http://<IP-ORACLE>:8000
//   3. Deploy. URL https://<worker>.<account>.workers.dev là cố định.
//
// Hỗ trợ:
//   - SSE /api/stream  : trả response stream nguyên vẹn, KHÔNG buffer.
//   - WebSocket upgrade: trả response 101 nguyên vẹn.
//   - Cookie/Set-Cookie, redirect, header đầy đủ.
//   - Free plan: 100,000 request/ngày — thoải mái cho bot tín hiệu.
// =====================================================================

const ORIGIN = "http://123.45.67.89:8000"; // <-- THAY BẰNG IP PUBLIC ORACLE

// Các header không được forward từ client (theo khuyến nghị Cloudflare)
const STRIP = new Set([
  "forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
  "x-forwarded-port", "x-original-url", "cf-connecting-ip", "cf-ray",
  "cf-ipcountry", "cf-visitor", "cf-access-client-id", "cf-access-authenticated-user-email",
]);

function buildHeaders(request, host) {
  const headers = new Headers();
  for (const [k, v] of request.headers) {
    if (!STRIP.has(k.toLowerCase())) headers.set(k, v);
  }
  const u = new URL(request.url);
  headers.set("Host", host);
  headers.set("X-Forwarded-Host", u.host);
  headers.set("X-Forwarded-Proto", u.protocol.replace(":", ""));
  headers.set("X-Forwarded-Port", u.port || (u.protocol === "https:" ? "443" : "80"));
  headers.set("X-Original-URL", request.url);
  return headers;
}

export default {
  async fetch(request, env, ctx) {
    const target = new URL(ORIGIN);
    const url = new URL(request.url);
    const upstreamUrl = new URL(target.origin + url.pathname + url.search);

    const init = {
      method: request.method,
      headers: buildHeaders(request, target.host),
      redirect: "manual",
    };
    if (!["GET", "HEAD"].includes(request.method)) {
      init.body = request.body;
      // duplex required when streaming a request body
      if (typeof request.body !== "undefined") init.duplex = "half";
    }

    let upstream;
    try {
      upstream = await fetch(upstreamUrl.toString(), init);
    } catch (e) {
      return new Response(
        "Origin unreachable. Kiểm tra IP trong ORIGIN và Oracle VM còn chạy.\n" + String(e),
        { status: 502, headers: { "content-type": "text/plain; charset=utf-8" } }
      );
    }

    // SSE / WebSocket: trả nguyên vẹn, không đọc body, không buffer.
    const ct = (upstream.headers.get("content-type") || "").toLowerCase();
    if (upstream.status === 101 || ct.includes("text/event-stream")) {
      return upstream;
    }

    // Response thường: cũng trả stream (không .text()) để giữ Set-Cookie nhiều cái.
    return upstream;
  },
};
