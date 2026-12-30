import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  getAccounts,
  getAuthStatus,
  getHealth,
  login,
  logout,
  setUnauthorizedHandler,
} from "../api/client";
import { SignInView } from "../components/SignInView";
import { TopStudioBar } from "../components/TopStudioBar";

const FRONTEND_ROOT = resolve(__dirname, "../..");

afterEach(() => {
  setUnauthorizedHandler(null);
  vi.unstubAllGlobals();
});

describe("Spec 010 frontend auth client", () => {
  it("passes credentials: same-origin and exempts /api/auth/* 401 from global unauthorized handler", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: {
            code: "invalid_credentials",
            message: "Incorrect passphrase. Please try again.",
          },
        }),
        {
          status: 401,
          headers: { "Content-Type": "application/json" },
        }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(login("wrong-pass")).rejects.toMatchObject({
      status: 401,
      code: "invalid_credentials",
      detail: "Incorrect passphrase. Please try again.",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/login",
      expect.objectContaining({ credentials: "same-origin", method: "POST" })
    );
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("extracts retryAfterSec on 429 rate-limited login responses", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: {
            code: "rate_limited",
            message: "Too many sign-in attempts. Try again in 5 minutes.",
            retry_after_sec: 295,
          },
        }),
        {
          status: 429,
          headers: {
            "Content-Type": "application/json",
            "Retry-After": "295",
          },
        }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    try {
      await login("wrong-pass");
      throw new Error("Expected login to reject");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(429);
      expect(apiErr.code).toBe("rate_limited");
      expect(apiErr.retryAfterSec).toBe(295);
    }
  });

  it("triggers global unauthorized handler on non-auth 401 and supports status + logout", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ auth_mode: "password", authenticated: true }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            detail: { code: "auth_required", message: "Sign in to access Chess Study Room." },
          }),
          { status: 401, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ auth_mode: "password", authenticated: false }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    vi.stubGlobal("fetch", fetchMock);

    const status = await getAuthStatus();
    expect(status).toEqual({ auth_mode: "password", authenticated: true });

    await expect(getAccounts()).rejects.toMatchObject({ status: 401 });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);

    const out = await logout();
    expect(out).toEqual({ auth_mode: "password", authenticated: false });
  });

  it("treats redacted /api/health payload as unauthorized instead of returning incomplete diagnostics", async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getHealth()).rejects.toMatchObject({
      status: 401,
      code: "auth_required",
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });
});

describe("Spec 010 SignInView and TopStudioBar auth + safe-area rendering", () => {
  it("renders Warm Study Room SignInView with session-expired notice and non-affiliation copy", () => {
    const html = renderToStaticMarkup(
      createElement(SignInView, {
        sessionExpired: true,
        onAuthenticated: () => {},
      })
    );

    expect(html).toContain("Sign in to your study.");
    expect(html).toContain("Your session expired. Sign in again to continue.");
    expect(html).toContain('type="password"');
    expect(html).toContain("Sign in");
    expect(html).toContain(
      "Chess Study Room is an independent tool and is not affiliated with Chess.com."
    );
    expect(html).toContain("pt-[env(safe-area-inset-top,0px)]");
  });

  it("shows quiet Sign out in TopStudioBar only in password mode when unlinked and applies top safe-area inset", () => {
    const baseProps = {
      account: null,
      activeTab: "overview" as const,
      onSelectTab: () => {},
      latestSync: null,
      health: null,
      healthError: null,
      userAgentConfigured: true,
      railOpen: true,
      analysisStatus: null,
      analysisBusy: false,
      analysisError: null,
      onBrandClick: () => {},
      onToggleRail: () => {},
      onTriggerSync: async () => {},
      onRequestUnlink: () => {},
      onUpdateAnalysisSettings: async () => {},
      onEnqueueBatchAnalysis: async () => {},
      onSignOut: async () => {},
    };

    const localHtml = renderToStaticMarkup(
      createElement(TopStudioBar, { ...baseProps, authMode: "local" })
    );
    expect(localHtml).not.toContain("Sign out");
    expect(localHtml).toContain("pt-[env(safe-area-inset-top,0px)]");
    expect(localHtml).toContain("h-[52px]");

    const passwordHtml = renderToStaticMarkup(
      createElement(TopStudioBar, { ...baseProps, authMode: "password" })
    );
    expect(passwordHtml).toContain("Sign out");
  });
});

describe("Spec 010 PWA manifest, service worker, offline page & HTML meta invariants", () => {
  it("publishes valid Warm Study Room standalone manifest.webmanifest", () => {
    const raw = readFileSync(
      resolve(FRONTEND_ROOT, "public/manifest.webmanifest"),
      "utf-8"
    );
    const manifest = JSON.parse(raw) as {
      name: string;
      short_name: string;
      display: string;
      start_url: string;
      scope: string;
      background_color: string;
      theme_color: string;
      icons: Array<{ src: string; sizes: string; purpose: string }>;
    };

    expect(manifest.name).toBe("Chess Study Room");
    expect(manifest.short_name).toBe("Chess Study Room");
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url).toBe("/");
    expect(manifest.scope).toBe("/");
    expect(manifest.background_color).toBe("#121110");
    expect(manifest.theme_color).toBe("#121110");
    expect(manifest.icons).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ src: "/icons/icon-192.png", sizes: "192x192", purpose: "any" }),
        expect.objectContaining({ src: "/icons/icon-512.png", sizes: "512x512", purpose: "any" }),
        expect.objectContaining({
          src: "/icons/icon-maskable-512.png",
          sizes: "512x512",
          purpose: "maskable",
        }),
      ])
    );
  });

  it("enforces strict /api bypass and /offline.html fallback in sw.js", () => {
    const sw = readFileSync(resolve(FRONTEND_ROOT, "public/sw.js"), "utf-8");
    expect(sw).toContain('url.pathname === "/api" || url.pathname.startsWith("/api/")');
    expect(sw).toContain("/offline.html");
    expect(sw).toContain('request.mode === "navigate"');
  });

  it("includes Warm Study Room offline page and full mobile PWA tags in index.html", () => {
    const offline = readFileSync(
      resolve(FRONTEND_ROOT, "public/offline.html"),
      "utf-8"
    );
    expect(offline).toContain("#121110");
    expect(offline).toContain("You&apos;re offline");
    expect(offline).toContain("Try again");

    const html = readFileSync(resolve(FRONTEND_ROOT, "index.html"), "utf-8");
    expect(html).toContain("viewport-fit=cover");
    expect(html).toContain('rel="manifest" href="/manifest.webmanifest"');
    expect(html).toContain('href="/icons/apple-touch-icon.png"');
    expect(html).toContain('name="theme-color" content="#121110"');
    expect(html).toContain('name="apple-mobile-web-app-capable" content="yes"');
    expect(html).toContain('content="black-translucent"');
  });

  it("includes Open Graph and Twitter Card link preview metadata with og-image.png", () => {
    const html = readFileSync(resolve(FRONTEND_ROOT, "index.html"), "utf-8");
    expect(html).toContain('rel="canonical" href="https://chessstudyroom.com/"');
    expect(html).toContain('property="og:title" content="Chess Study Room"');
    expect(html).toContain('property="og:url" content="https://chessstudyroom.com/"');
    expect(html).toContain(
      'property="og:image" content="https://chessstudyroom.com/og-image.png"'
    );
    expect(html).toContain('name="twitter:card" content="summary_large_image"');
    expect(html).toContain(
      'name="twitter:image" content="https://chessstudyroom.com/og-image.png"'
    );

    const ogImagePath = resolve(FRONTEND_ROOT, "public/og-image.png");
    expect(existsSync(ogImagePath)).toBe(true);
    const pngSignature = readFileSync(ogImagePath).subarray(0, 8);
    expect(pngSignature.equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))).toBe(
      true
    );
  });
});
