const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    "access-control-allow-origin": "*",
  },
});

async function checkOrigin(env) {
  const checkedAt = new Date().toISOString();
  let result;
  try {
    if (!env.ORIGIN_HEALTH_URL) throw new Error("ORIGIN_HEALTH_URL is not configured");
    const response = await fetch(env.ORIGIN_HEALTH_URL, {
      method: "GET",
      headers: { "accept": "application/json" },
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error("Origin returned HTTP " + response.status);
    const body = await response.json();
    if (body.service !== "CONVOMITRA" || body.status !== "online") {
      throw new Error("Origin returned an unexpected status payload");
    }
    result = { status: "online", lastChecked: checkedAt };
  } catch (_) {
    result = { status: "offline", lastChecked: checkedAt };
  }
  await env.STATUS_KV.put("service-status", JSON.stringify(result), { expirationTtl: 600 });
  return result;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/api/status" && request.method === "GET") {
      const raw = await env.STATUS_KV.get("service-status");
      if (!raw) return json({ status: "unknown", lastChecked: null, dashboardUrl: null });
      const value = JSON.parse(raw);
      return json({
        ...value,
        dashboardUrl: value.status === "online" ? (env.DASHBOARD_URL || null) : null,
      });
    }
    if (url.pathname === "/api/status" && request.method === "OPTIONS") {
      return new Response(null, { headers: {
        "access-control-allow-origin": "*",
        "access-control-allow-methods": "GET, OPTIONS",
        "access-control-allow-headers": "Content-Type",
      }});
    }
    return json({ error: "Not found" }, 404);
  },
  async scheduled(_controller, env, ctx) {
    ctx.waitUntil(checkOrigin(env));
  },
};