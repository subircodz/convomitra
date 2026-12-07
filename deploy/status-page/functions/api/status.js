export async function onRequestGet({ env }) {
  const raw = await env.STATUS_KV.get("service-status");
  const headers = {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
  };
  if (!raw) {
    return new Response(JSON.stringify({
      status: "unknown",
      lastChecked: null,
      dashboardUrl: null,
    }), { headers });
  }
  const value = JSON.parse(raw);
  return new Response(JSON.stringify({
    ...value,
    dashboardUrl: value.status === "online" ? (env.DASHBOARD_URL || null) : null,
  }), { headers });
}
