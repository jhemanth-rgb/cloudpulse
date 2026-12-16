import crypto from "crypto";
import { NextRequest, NextResponse } from "next/server";

export const ACCESS_COOKIE = "cp_access";
export const REFRESH_COOKIE = "cp_refresh";
export const CSRF_COOKIE = "cp_csrf";

export interface RotatedAuthPayload {
  access_token: string;
  refresh_token?: string;
  expires_in?: number;
}

export function getBackendBaseUrl(): string {
  const configured =
    process.env.BACKEND_INTERNAL_URL || process.env.NEXT_PUBLIC_API_URL || "";
  if (process.env.VERCEL === "1") {
    const trimmed = configured.trim().replace(/\/+$/, "");
    if (!trimmed) {
      throw new Error("BACKEND_INTERNAL_URL is not configured for Vercel runtime");
    }
    try {
      const parsed = new URL(trimmed);
      if (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1") {
        throw new Error("BACKEND_INTERNAL_URL cannot target localhost on Vercel");
      }
    } catch (err) {
      if (err instanceof Error && err.message.includes("BACKEND_INTERNAL_URL")) {
        throw err;
      }
      throw new Error("BACKEND_INTERNAL_URL is invalid");
    }
    return trimmed;
  }
  const raw = configured || "http://localhost:8000";
  return raw.replace(/\/+$/, "");
}

export function isHttpsRequest(req: NextRequest): boolean {
  const proto = req.headers.get("x-forwarded-proto");
  if (proto) {
    return proto.split(",")[0].trim() === "https";
  }
  return req.nextUrl.protocol === "https:";
}

export function verifyCsrfAndOrigin(req: NextRequest): string | null {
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
  if (
    cookieToken.length < 32 ||
    headerToken.length < 32 ||
    cookieToken.length !== headerToken.length
  ) {
    return "Missing or invalid CSRF token";
  }
  const matched = crypto.timingSafeEqual(Buffer.from(cookieToken), Buffer.from(headerToken));
  return matched ? null : "CSRF token mismatch";
}

export function setSessionCookies(
  res: NextResponse,
  req: NextRequest,
  payload: RotatedAuthPayload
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

export function clearSessionCookies(res: NextResponse, req: NextRequest) {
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

export async function refreshUpstreamSession(
  backendBase: string,
  refreshCookie: string
): Promise<RotatedAuthPayload | null> {
  if (!refreshCookie) return null;
  const refreshRes = await fetch(`${backendBase}/api/v1/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshCookie }),
    cache: "no-store",
  });
  if (!refreshRes.ok) return null;
  return (await refreshRes.json()) as RotatedAuthPayload;
}
