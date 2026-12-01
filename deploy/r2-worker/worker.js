/**
 * BORAN — Cloudflare R2 Worker
 *
 * Uç noktalar:
 *   POST /perflog
 *     -> Performans log JSON objesini isletim sistemine ozel klasore yazar:
 *        perflogs/windows/<cihaz>/perflog.json
 *        perflogs/macos/<cihaz>/perflog.json
 *        perflogs/linux/<cihaz>/perflog.json
 *
 *   GET /model/best.pt
 *     -> R2 bucket icindeki models/best.pt dosyasini indirir (salt-okunur).
 *
 * Guvenlik:
 *   - R2 erisim anahtarlari istemcide degil, sadece Worker binding'inde bulunur.
 *   - Silme veya listeleme ucu yoktur (sadece perflog PUT + model GET).
 *   - UPLOAD_TOKEN secret tanimliysa POST /perflog icin X-Boran-Token zorunludur.
 */

const ALLOWED_PLATFORMS = new Set(["windows", "macos", "linux"]);
const MAX_PERFLOG_BYTES = 1024 * 1024; // 1 MB

function sanitizeDevice(raw) {
  const clean = String(raw || "unknown")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9._-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return clean || "unknown";
}

function jsonResp(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    // ── 1) Tek sabit YOLO modelini indir (GET /model/best.pt) ──
    if (request.method === "GET" && url.pathname === "/model/best.pt") {
      const obj = await env.BORAN_BUCKET.get("models/best.pt");
      if (!obj) {
        return jsonResp({ error: "models/best.pt R2 bucket icinde bulunamadi" }, 404);
      }
      const headers = new Headers();
      obj.writeHttpMetadata(headers);
      headers.set("etag", obj.httpEtag);
      headers.set("Content-Type", "application/octet-stream");
      headers.set("Content-Disposition", 'attachment; filename="best.pt"');
      if (typeof obj.size === "number") {
        headers.set("Content-Length", String(obj.size));
      }
      return new Response(obj.body, { headers });
    }

    // ── 2) Performans logunu OS bazli klasore yaz (POST /perflog) ──
    if (request.method === "POST" && url.pathname === "/perflog") {
      if (env.UPLOAD_TOKEN) {
        const token = request.headers.get("X-Boran-Token") || "";
        if (token !== env.UPLOAD_TOKEN) {
          return jsonResp({ error: "Yetkisiz istek" }, 401);
        }
      }

      const rawText = await request.text();
      if (!rawText || rawText.length > MAX_PERFLOG_BYTES) {
        return jsonResp({ error: "Gecersiz veya cok buyuk govde (max 1 MB)" }, 400);
      }

      let parsed;
      try {
        parsed = JSON.parse(rawText);
      } catch {
        return jsonResp({ error: "Gecersiz JSON" }, 400);
      }

      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        return jsonResp({ error: "Perflog tek bir JSON object olmalidir" }, 400);
      }

      const platformHeader = (
        request.headers.get("X-Boran-Platform") ||
        parsed?.sistem?.platform ||
        ""
      )
        .trim()
        .toLowerCase();

      if (!ALLOWED_PLATFORMS.has(platformHeader)) {
        return jsonResp(
          { error: "Gecersiz platform (windows | macos | linux beklenir)" },
          400
        );
      }

      const device = sanitizeDevice(
        request.headers.get("X-Boran-Device") || parsed?.sistem?.cihaz_id
      );

      // Isletim sistemine gore ayri klasor, her cihazin kendi perflog.json dosyasi
      const key = `perflogs/${platformHeader}/${device}/perflog.json`;

      await env.BORAN_BUCKET.put(key, JSON.stringify(parsed, null, 2), {
        httpMetadata: { contentType: "application/json; charset=utf-8" },
        customMetadata: {
          platform: platformHeader,
          device,
          updatedAt: new Date().toISOString(),
        },
      });

      return jsonResp({ ok: true, key }, 200);
    }

    return jsonResp({ error: "Bulunamadi" }, 404);
  },
};
