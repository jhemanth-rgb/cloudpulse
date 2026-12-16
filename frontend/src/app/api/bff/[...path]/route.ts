import crypto from "crypto";
import { NextRequest, NextResponse } from "next/server";
import {
  ACCESS_COOKIE,
  CSRF_COOKIE,
  REFRESH_COOKIE,
  clearSessionCookies,
  getBackendBaseUrl,
  isHttpsRequest,
  refreshUpstreamSession,
  setSessionCookies,
  verifyCsrfAndOrigin,
  type RotatedAuthPayload,
} from "@/lib/bff-auth";

const ALLOWED_PATH_RE =
  /^v1\/(auth|organizations|connections|audit-logs|ingestion|analytics|anomalies|waste|forecasting|budgets|optimization|savings-ledger|demo)(\/.*)?$/;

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

  let backendBase: string;
  try {
    backendBase = getBackendBaseUrl();
  } catch (err) {
    return NextResponse.json(
      {
        error: {
          code: "BACKEND_UNCONFIGURED",
          message: err instanceof Error ? err.message : "Backend URL is not configured",
          details: {},
        },
      },
      { status: 503, headers: { "Cache-Control": "no-store" } }
    );
  }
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

  let upstream: Response;
  try {
    upstream = await execUpstream(effectiveAccess);
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "UPSTREAM_UNAVAILABLE",
          message: "Backend service is temporarily unreachable.",
          details: {},
        },
      },
      { status: 503, headers: { "Cache-Control": "no-store" } }
    );
  }
  let rotatedAuthPayload: RotatedAuthPayload | null = null;

  const isAuthBootstrapRoute =
    relPath === "v1/auth/login" ||
    relPath === "v1/auth/register" ||
    relPath === "v1/auth/refresh" ||
    relPath === "v1/auth/logout" ||
    relPath === "v1/demo/session";

  if (upstream.status === 401 && refreshCookie && !isAuthBootstrapRoute) {
    const refreshed = await refreshUpstreamSession(backendBase, refreshCookie).catch(() => null);
    if (refreshed) {
      rotatedAuthPayload = refreshed;
      effectiveAccess = refreshed.access_token;
      try {
        upstream = await execUpstream(effectiveAccess);
      } catch {
        return NextResponse.json(
          {
            error: {
              code: "UPSTREAM_UNAVAILABLE",
              message: "Backend service is temporarily unreachable.",
              details: {},
            },
          },
          { status: 503, headers: { "Cache-Control": "no-store" } }
        );
      }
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

  const rawText = await upstream.text();
  let jsonBody: Record<string, unknown>;
  try {
    jsonBody = JSON.parse(rawText) as Record<string, unknown>;
  } catch {
    jsonBody = {
      error: {
        code: upstream.status === 503 ? "SERVICE_UNAVAILABLE" : "UPSTREAM_ERROR",
        message: "Upstream returned an unexpected non-JSON response.",
        details: {},
      },
    };
  }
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
