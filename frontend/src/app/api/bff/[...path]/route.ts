import crypto from "crypto";
import { NextRequest, NextResponse } from "next/server";

const ACCESS_COOKIE = "cp_access";
const REFRESH_COOKIE = "cp_refresh";
const CSRF_COOKIE = "cp_csrf";

const ALLOWED_PATH_RE =
  /^v1\/(auth|organizations|connections|audit-logs|ingestion|analytics|anomalies|waste|forecasting|budgets|optimization|savings-ledger|demo)(\/.*)?$/;

function getBackendBaseUrl(): string {
  const raw =
    process.env.BACKEND_INTERNAL_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://localhost:8000";
  return raw.replace(/\/+$/, "");
}

function isHttpsRequest(req: NextRequest): boolean {
  const proto = req.headers.get("x-forwarded-proto");
  if (proto) {
    return proto.split(",")[0].trim() === "https";
  }
  return req.nextUrl.protocol === "https:";
}

function verifyCsrfAndOrigin(req: NextRequest): string | null {
  const method = req.method.toUpperCase();
  if (method === "GET" || method === "HEAD" || method === "OPTIONS") {
    return null;
  }

  const expectedHost = (req.headers.get("x-forwarded-host") || req.headers.get("host") || "")
    .split(",")[0]
    .trim()
    .toLowerCase();

  const origin = req.headers.get("origin");
  if (origin) {
    try {
      if (new URL(origin).host.toLowerCase() !== expectedHost) {
        return "Cross-origin state-changing request rejected";
      }
    } catch {
      return "Malformed Origin header";
    }
  } else {
    const referer = req.headers.get("referer");
    if (referer) {
      try {
        if (new URL(referer).host.toLowerCase() !== expectedHost) {
          return "Cross-origin Referer rejected";
        }
      } catch {
        return "Malformed Referer header";
      }
    }
  }

  const cookieToken = req.cookies.get(CSRF_COOKIE)?.value || "";
  const headerToken = req.headers.get("x-csrf-token") || "";
  if (cookieToken.length < 32 || headerToken.length < 32 || cookieToken.length !== headerToken.length) {
    return "Missing or invalid CSRF token";
  }
  const matched = crypto.timingSafeEqual(Buffer.from(cookieToken), Buffer.from(headerToken));
  return matched ? null : "CSRF token mismatch";
}

function setSessionCookies(
  res: NextResponse,
  req: NextRequest,
  payload: { access_token: string; refresh_token?: string; expires_in?: number }
) {
  const secure = isHttpsRequest(req);
  res.cookies.set({
    name: ACCESS_COOKIE,
    value: payload.access_token,
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    maxAge: typeof payload.expires_in === "number" ? payload.expires_in : 900,
  });
  if (payload.refresh_token) {
    res.cookies.set({
      name: REFRESH_COOKIE,
      value: payload.refresh_token,
      httpOnly: true,
      sameSite: "lax",
      secure,
      path: "/",
      maxAge: 60 * 60 * 24 * 7,
    });
  } else {
    res.cookies.set({
      name: REFRESH_COOKIE,
      value: "",
      httpOnly: true,
      sameSite: "lax",
      secure,
      path: "/",
      maxAge: 0,
    });
  }
}

function clearSessionCookies(res: NextResponse, req: NextRequest) {
  const secure = isHttpsRequest(req);
  for (const name of [ACCESS_COOKIE, REFRESH_COOKIE]) {
    res.cookies.set({
      name,
      value: "",
      httpOnly: true,
      sameSite: "lax",
      secure,
      path: "/",
      maxAge: 0,
    });
  }
}

async function handleProxy(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  const { path } = await context.params;
  const relPath = path.join("/");
  if (!ALLOWED_PATH_RE.test(relPath)) {
    return NextResponse.json(
      { error: { code: "NOT_FOUND", message: "Unsupported API route", details: {} } },
      { status: 404 }
    );
  }

  const csrfError = verifyCsrfAndOrigin(req);
  if (csrfError) {
    return NextResponse.json(
      { error: { code: "CSRF_VALIDATION_FAILED", message: csrfError, details: {} } },
      { status: 403 }
    );
  }

  const backendBase = getBackendBaseUrl();
  const targetUrl = `${backendBase}/api/${relPath}${req.nextUrl.search}`;

  const rawBody =
    req.method === "GET" || req.method === "HEAD" ? undefined : await req.text();

  const forwardHeaders = new Headers();
  const ct = req.headers.get("content-type");
  if (ct) forwardHeaders.set("Content-Type", ct);
  const orgHdr = req.headers.get("x-organization-id");
  if (orgHdr) forwardHeaders.set("X-Organization-Id", orgHdr);
  const reqId = req.headers.get("x-request-id");
  if (reqId) forwardHeaders.set("X-Request-Id", reqId);
  const ua = req.headers.get("user-agent");
  if (ua) forwardHeaders.set("User-Agent", ua);

  let effectiveAccess = req.cookies.get(ACCESS_COOKIE)?.value || "";
  const refreshCookie = req.cookies.get(REFRESH_COOKIE)?.value || "";

  let outboundBody = rawBody;
  if (relPath === "v1/auth/logout") {
    outboundBody = JSON.stringify({ refresh_token: refreshCookie || null });
    forwardHeaders.set("Content-Type", "application/json");
  }

  const execUpstream = async (token: string) => {
    const hdrs = new Headers(forwardHeaders);
    if (token) {
      hdrs.set("Authorization", `Bearer ${token}`);
    } else {
      hdrs.delete("Authorization");
    }
    return fetch(targetUrl, {
      method: req.method,
      headers: hdrs,
      body: outboundBody,
      cache: "no-store",
    });
  };

  let upstream = await execUpstream(effectiveAccess);
  let rotatedAuthPayload: {
    access_token: string;
    refresh_token?: string;
    expires_in?: number;
  } | null = null;

  const isAuthBootstrapRoute =
    relPath === "v1/auth/login" ||
    relPath === "v1/auth/register" ||
    relPath === "v1/auth/refresh" ||
    relPath === "v1/auth/logout" ||
    relPath === "v1/demo/session";

  if (upstream.status === 401 && refreshCookie && !isAuthBootstrapRoute) {
    const refreshRes = await fetch(`${backendBase}/api/v1/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshCookie }),
      cache: "no-store",
    });
    if (refreshRes.ok) {
      const refreshed = (await refreshRes.json()) as {
        access_token: string;
        refresh_token?: string;
        expires_in?: number;
      };
      rotatedAuthPayload = refreshed;
      effectiveAccess = refreshed.access_token;
      upstream = await execUpstream(effectiveAccess);
    }
  }

  if (upstream.status === 204) {
    const res204 = new NextResponse(null, { status: 204 });
    if (relPath === "v1/auth/logout") {
      clearSessionCookies(res204, req);
    } else if (rotatedAuthPayload) {
      setSessionCookies(res204, req, rotatedAuthPayload);
    }
    return res204;
  }

  const upstreamCt = upstream.headers.get("content-type") || "application/json";
  const isJson = upstreamCt.includes("application/json");

  if (!isJson) {
    const bytes = await upstream.arrayBuffer();
    const passthrough = new NextResponse(bytes, {
      status: upstream.status,
      headers: {
        "Content-Type": upstreamCt,
        "Cache-Control": "no-store",
        ...(upstream.headers.get("content-disposition")
          ? { "Content-Disposition": upstream.headers.get("content-disposition") as string }
          : {}),
      },
    });
    if (rotatedAuthPayload) {
      setSessionCookies(passthrough, req, rotatedAuthPayload);
    }
    return passthrough;
  }

  const jsonBody = (await upstream.json()) as Record<string, unknown>;
  const isTokenIssuer =
    upstream.ok &&
    (relPath === "v1/auth/login" ||
      relPath === "v1/auth/register" ||
      relPath === "v1/auth/refresh" ||
      relPath === "v1/demo/session") &&
    typeof jsonBody.access_token === "string";

  let responseData = jsonBody;
  if (isTokenIssuer) {
    // Strip raw JWT/refresh tokens from browser response; issue HttpOnly SameSite cookies instead.
    responseData = {
      ...jsonBody,
      access_token: "__httponly_cookie__",
      refresh_token: "",
    };
  }

  const res = NextResponse.json(responseData, {
    status: upstream.status,
    headers: { "Cache-Control": "no-store" },
  });

  // Always issue CSRF cookie if absent so SPA mutations immediately have double-submit token
  if (!req.cookies.get(CSRF_COOKIE)?.value) {
    res.cookies.set({
      name: CSRF_COOKIE,
      value: crypto.randomBytes(24).toString("hex"),
      httpOnly: false,
      sameSite: "lax",
      secure: isHttpsRequest(req),
      path: "/",
      maxAge: 60 * 60 * 24,
    });
  }

  if (isTokenIssuer) {
    setSessionCookies(res, req, {
      access_token: jsonBody.access_token as string,
      refresh_token:
        typeof jsonBody.refresh_token === "string" ? jsonBody.refresh_token : undefined,
      expires_in: typeof jsonBody.expires_in === "number" ? jsonBody.expires_in : 900,
    });
  } else if (rotatedAuthPayload) {
    setSessionCookies(res, req, rotatedAuthPayload);
  } else if (upstream.status === 401 && !isAuthBootstrapRoute) {
    clearSessionCookies(res, req);
  }

  return res;
}

export const GET = handleProxy;
export const POST = handleProxy;
export const PUT = handleProxy;
export const PATCH = handleProxy;
export const DELETE = handleProxy;
