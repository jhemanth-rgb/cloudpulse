export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

interface ApiRequestOptions extends RequestInit {
  accessToken?: string | null;
  organizationId?: string | null;
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${name}=`;
  const parts = document.cookie.split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

async function ensureCsrfToken(): Promise<string> {
  const existing = readCookie("cp_csrf");
  if (existing && existing.length >= 32) {
    return existing;
  }
  await fetch("/api/bff/csrf", {
    method: "GET",
    credentials: "same-origin",
    cache: "no-store",
  });
  return readCookie("cp_csrf") || "";
}

function toBffPath(path: string): string {
  if (path.startsWith("/api/v1/")) {
    return `/api/bff/v1/${path.slice("/api/v1/".length)}`;
  }
  if (path.startsWith("/api/bff/")) {
    return path;
  }
  return `/api/bff${path.startsWith("/") ? "" : "/"}${path}`;
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { organizationId, headers, method = "GET", ...rest } = options;
  // Note: accessToken option is retained strictly as an authenticated-state marker; real JWTs live in HttpOnly cookies.
  void options.accessToken;

  const upperMethod = method.toUpperCase();
  const mergedHeaders: Record<string, string> = {
    "Content-Type": "application/json",
    ...(headers as Record<string, string> | undefined),
  };

  if (organizationId) {
    mergedHeaders["X-Organization-Id"] = organizationId;
  }

  if (!["GET", "HEAD", "OPTIONS"].includes(upperMethod)) {
    const csrfToken = await ensureCsrfToken();
    if (csrfToken) {
      mergedHeaders["X-CSRF-Token"] = csrfToken;
    }
  }

  const response = await fetch(toBffPath(path), {
    ...rest,
    method: upperMethod,
    credentials: "same-origin",
    headers: mergedHeaders,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const body = isJson ? await response.json() : null;

  if (!response.ok) {
    const errObj = body?.error;
    throw new ApiError(
      response.status,
      errObj?.code || "REQUEST_FAILED",
      errObj?.message || `Request failed with status ${response.status}`,
      errObj?.details || {}
    );
  }

  return body as T;
}
