import { generateClientTokenFromReadWriteToken } from "@vercel/blob/client";
import { NextRequest, NextResponse } from "next/server";
import {
  ACCESS_COOKIE,
  REFRESH_COOKIE,
  clearSessionCookies,
  getBackendBaseUrl,
  refreshUpstreamSession,
  setSessionCookies,
  verifyCsrfAndOrigin,
  type RotatedAuthPayload,
} from "@/lib/bff-auth";

interface AuthorizedUploadMetadata {
  upload_id: string;
  organization_id: string;
  storage_key: string;
  content_type: string;
  max_upload_bytes: number;
  expires_in_seconds: number;
}

export async function POST(req: NextRequest): Promise<NextResponse> {
  const csrfError = verifyCsrfAndOrigin(req);
  if (csrfError) {
    return NextResponse.json(
      { error: { code: "CSRF_VALIDATION_FAILED", message: csrfError, details: {} } },
      { status: 403 }
    );
  }

  let bodyText: string;
  try {
    bodyText = await req.text();
    JSON.parse(bodyText);
  } catch {
    return NextResponse.json(
      { error: { code: "INVALID_JSON", message: "Invalid upload authorization request.", details: {} } },
      { status: 400 }
    );
  }

  const backendBase = getBackendBaseUrl();
  const targetUrl = `${backendBase}/api/v1/ingestion/uploads/authorize-client`;

  const forwardHeaders = new Headers({ "Content-Type": "application/json" });
  const orgHdr = req.headers.get("x-organization-id");
  if (orgHdr) forwardHeaders.set("X-Organization-Id", orgHdr);
  const reqId = req.headers.get("x-request-id");
  if (reqId) forwardHeaders.set("X-Request-Id", reqId);

  const execAuthorize = async (token: string) => {
    const hdrs = new Headers(forwardHeaders);
    if (token) hdrs.set("Authorization", `Bearer ${token}`);
    return fetch(targetUrl, {
      method: "POST",
      headers: hdrs,
      body: bodyText,
      cache: "no-store",
    });
  };

  let accessToken = req.cookies.get(ACCESS_COOKIE)?.value || "";
  const refreshCookie = req.cookies.get(REFRESH_COOKIE)?.value || "";
  let rotatedAuth: RotatedAuthPayload | null = null;

  let upstream = await execAuthorize(accessToken);
  if (upstream.status === 401 && refreshCookie) {
    const refreshed = await refreshUpstreamSession(backendBase, refreshCookie);
    if (refreshed) {
      rotatedAuth = refreshed;
      accessToken = refreshed.access_token;
      upstream = await execAuthorize(accessToken);
    }
  }

  const upstreamJson = (await upstream.json().catch(() => null)) as Record<string, unknown> | null;
  if (!upstream.ok || !upstreamJson) {
    const errRes = NextResponse.json(
      upstreamJson || {
        error: { code: "UPLOAD_AUTHORIZATION_FAILED", message: "Upload not authorized.", details: {} },
      },
      { status: upstream.status, headers: { "Cache-Control": "no-store" } }
    );
    if (upstream.status === 401) {
      clearSessionCookies(errRes, req);
    } else if (rotatedAuth) {
      setSessionCookies(errRes, req, rotatedAuth);
    }
    return errRes;
  }

  const blobToken = (process.env.BLOB_READ_WRITE_TOKEN || "").trim();
  if (!blobToken || blobToken.includes("REPLACE_") || !blobToken.startsWith("vercel_blob_rw_")) {
    return NextResponse.json(
      {
        error: {
          code: "BLOB_STORAGE_UNCONFIGURED",
          message: "Vercel Blob server credentials are not configured.",
          details: {},
        },
      },
      { status: 503, headers: { "Cache-Control": "no-store" } }
    );
  }

  const authorized = upstreamJson as unknown as AuthorizedUploadMetadata;
  const expectedPrefix = `orgs/${authorized.organization_id}/staging/${authorized.upload_id}/`;
  if (!authorized.storage_key.startsWith(expectedPrefix)) {
    return NextResponse.json(
      {
        error: {
          code: "INVALID_TENANT_PATH",
          message: "Authorized storage key failed tenant prefix verification.",
          details: {},
        },
      },
      { status: 400, headers: { "Cache-Control": "no-store" } }
    );
  }

  const ttlMs = Math.min(300, Math.max(60, authorized.expires_in_seconds || 300)) * 1000;
  const clientToken = await generateClientTokenFromReadWriteToken({
    token: blobToken,
    pathname: authorized.storage_key,
    allowedContentTypes: [authorized.content_type],
    maximumSizeInBytes: authorized.max_upload_bytes,
    addRandomSuffix: false,
    allowOverwrite: true,
    validUntil: Date.now() + ttlMs,
  });

  const okRes = NextResponse.json(
    {
      upload_id: authorized.upload_id,
      storage_key: authorized.storage_key,
      content_type: authorized.content_type,
      max_upload_bytes: authorized.max_upload_bytes,
      expires_in_seconds: authorized.expires_in_seconds,
      client_token: clientToken,
    },
    { status: 200, headers: { "Cache-Control": "no-store" } }
  );
  if (rotatedAuth) {
    setSessionCookies(okRes, req, rotatedAuth);
  }
  return okRes;
}
