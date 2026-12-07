export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;

    if (path === "/" || path === "/index.html" || path === "/favicon.svg") {
      return env.ASSETS.fetch(request);
    }

    if (!(path.startsWith("/api/") || path.startsWith("/auth/") || path === "/app")) {
      return env.ASSETS.fetch(request);
    }

    if (!env.BACKEND_ORIGIN || !env.PROXY_SECRET) {
      return offline();
    }

    let origin;
    try {
      origin = new URL(env.BACKEND_ORIGIN);
      if (origin.protocol !== "https:" && origin.hostname !== "127.0.0.1") {
        return new Response("Backend origin must use HTTPS.", { status: 500 });
      }
    } catch {
      return new Response("Backend origin is not configured correctly.", { status: 500 });
    }

    const upstream = new URL(path + url.search, origin);
    const headers = new Headers(request.headers);
    headers.delete("host");
    headers.set("X-Convomitra-Proxy-Token", env.PROXY_SECRET);
    headers.set("X-Forwarded-Host", url.host);
    headers.set("X-Forwarded-Proto", url.protocol.slice(0, -1));

    const init = {
      method: request.method,
      headers,
      redirect: "manual"
    };
    if (request.method !== "GET" && request.method !== "HEAD") {
      init.body = request.body;
    }

    try {
      const response = await fetch(new Request(upstream, init));
      const responseHeaders = new Headers(response.headers);
      responseHeaders.set("Cache-Control", "no-store");
      return new Response(response.body, {
        status: response.status,
        statusText: response.statusText,
        headers: responseHeaders
      });
    } catch {
      return offline();
    }
  }
};

function offline() {
  return Response.json({
    error: "CONVOMITRA is currently offline. Please contact Subir to turn on the server."
  }, {
    status: 503,
    headers: { "Cache-Control": "no-store" }
  });
}
