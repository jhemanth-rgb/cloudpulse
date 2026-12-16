import { expect, test } from "@playwright/test";

test.describe("Stage 11 — Vercel Blob BFF Client-Token Security", () => {
  test("BFF blob-upload route enforces CSRF, authentication, and rejects unauthenticated callers", async ({
    page,
  }) => {
    await page.goto("/login");

    // 1. Missing CSRF header must be blocked 403
    const noCsrfStatus = await page.evaluate(async () => {
      const r = await fetch("/api/bff/v1/ingestion/blob-upload", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: "cur.csv",
          file_size_bytes: 128,
          content_type: "text/csv",
          provider_hint: "auto",
        }),
      });
      return r.status;
    });
    expect(noCsrfStatus).toBe(403);

    // 2. Valid CSRF cookie + unauthenticated browser must fail upstream auth (401) without issuing token
    await page.evaluate(async () => {
      await fetch("/api/bff/csrf", { method: "GET", credentials: "same-origin" });
    });
    const csrfCookie = (await page.context().cookies()).find((c) => c.name === "cp_csrf");
    expect(csrfCookie?.value).toBeTruthy();

    const unauthStatus = await page.evaluate(async (csrf) => {
      const r = await fetch("/api/bff/v1/ingestion/blob-upload", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
        },
        body: JSON.stringify({
          filename: "cur.csv",
          file_size_bytes: 128,
          content_type: "text/csv",
          provider_hint: "auto",
        }),
      });
      return r.status;
    }, csrfCookie?.value || "");
    expect(unauthStatus).toBe(401);
  });
});
