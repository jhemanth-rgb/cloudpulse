import crypto from "crypto";
import { NextRequest, NextResponse } from "next/server";

export const CSRF_COOKIE = "cp_csrf";

function isHttpsRequest(req: NextRequest): boolean {
  const proto = req.headers.get("x-forwarded-proto");
  if (proto) {
    return proto.split(",")[0].trim() === "https";
  }
  return req.nextUrl.protocol === "https:";
}

export async function GET(req: NextRequest): Promise<NextResponse> {
  const existing = req.cookies.get(CSRF_COOKIE)?.value;
  const token = existing && existing.length >= 32 ? existing : crypto.randomBytes(24).toString("hex");
  const res = NextResponse.json({ ok: true });
  res.cookies.set({
    name: CSRF_COOKIE,
    value: token,
    httpOnly: false,
    sameSite: "lax",
    secure: isHttpsRequest(req),
    path: "/",
    maxAge: 60 * 60 * 24,
  });
  return res;
}
