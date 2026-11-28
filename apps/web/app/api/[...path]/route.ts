import type { NextRequest } from "next/server";

export const runtime = "nodejs";

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (path[0] !== "v1" || path.length < 2 || path.some((part) => !/^[\w-]+$/.test(part))) {
    return Response.json({ detail: "Route not found" }, { status: 404 });
  }
  const base = process.env.FINSHIELD_API_URL || "http://127.0.0.1:8000";
  const target = new URL("/" + path.join("/"), base);
  target.search = request.nextUrl.search;
  const headers = new Headers();
  for (const name of ["origin", "cookie", "x-csrf-token", "content-type", "content-encoding"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const options: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers,
    redirect: "manual",
    cache: "no-store",
    signal: AbortSignal.any([request.signal, AbortSignal.timeout(25_000)]),
  };
  if (request.body) {
    options.body = request.body;
    options.duplex = "half";
  }
  try {
    const upstream = await fetch(target, options);
    const out = new Headers({ "cache-control": "no-store" });
    for (const name of ["content-type", "retry-after", "x-request-id"]) {
      const value = upstream.headers.get(name);
      if (value) out.set(name, value);
    }
    for (const cookie of upstream.headers.getSetCookie()) out.append("set-cookie", cookie);
    return new Response(upstream.body, { status: upstream.status, headers: out });
  } catch {
    return Response.json({ detail: "FinShield API is unavailable" }, { status: 502 });
  }
}

export { proxy as GET, proxy as POST, proxy as PATCH };
