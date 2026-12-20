import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  acceptInvite,
  approveAdminInviteRequest,
  deleteMyAccount,
  forgotPassword,
  login,
  requestInvite,
  saveUserByok,
} from "../api/client";
import { InviteAcceptView } from "../components/InviteAcceptView";
import { ResetPasswordView } from "../components/ResetPasswordView";
import { SignInView } from "../components/SignInView";
import { TopStudioBar } from "../components/TopStudioBar";

afterEach(() => {
  vi.unstubAllGlobals();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Spec 011 multiuser auth, BYOK & admin client/UI", () => {
  it("renders email+password sign-in, request invite tab & privacy link in multiuser mode", () => {
    const html = renderToStaticMarkup(
      createElement(SignInView, {
        authMode: "multiuser",
        onAuthenticated: () => {},
      })
    );
    expect(html).toContain("Invite-only beta");
    expect(html).toContain("Request invite");
    expect(html).toContain("Forgot password?");
    expect(html).toContain("Privacy");
    expect(html).toContain('id="signin-email"');
  });

  it("keeps single-passphrase sign-in unchanged in password mode", () => {
    const html = renderToStaticMarkup(
      createElement(SignInView, {
        authMode: "password",
        onAuthenticated: () => {},
      })
    );
    expect(html).toContain("Private study archive");
    expect(html).not.toContain("Request invite");
    expect(html).not.toContain('id="signin-email"');
  });

  it("renders invite acceptance and password reset views cleanly", () => {
    const inviteHtml = renderToStaticMarkup(
      createElement(InviteAcceptView, {
        token: "sample-token-1234567890",
        onAccepted: () => {},
        onBackToSignIn: () => {},
      })
    );
    expect(inviteHtml).toContain("Beta invite");

    const resetHtml = renderToStaticMarkup(
      createElement(ResetPasswordView, {
        token: "sample-token-1234567890",
        onBackToSignIn: () => {},
      })
    );
    expect(resetHtml).toContain("Set a new password.");
    expect(resetHtml).toContain("min 8 characters");
  });

  it("shows Admin button only for admin users in multiuser mode", () => {
    const baseProps = {
      account: null,
      activeTab: "overview" as const,
      onSelectTab: () => {},
      latestSync: null,
      health: null,
      healthError: null,
      userAgentConfigured: true,
      railOpen: false,
      analysisStatus: null,
      analysisBusy: false,
      analysisError: null,
      onBrandClick: () => {},
      onToggleRail: () => {},
      onTriggerSync: async () => {},
      onRequestUnlink: () => {},
      onUpdateAnalysisSettings: async () => {},
      onEnqueueBatchAnalysis: async () => {},
      authMode: "multiuser" as const,
      onOpenAccountSettings: () => {},
      onOpenAdminConsole: () => {},
      onSignOut: async () => {},
    };

    const adminHtml = renderToStaticMarkup(
      createElement(TopStudioBar, {
        ...baseProps,
        authUser: {
          id: 1,
          email: "owner@chesscoach.app",
          display_name: "Owner",
          role: "admin",
        },
      })
    );
    expect(adminHtml).toContain("Admin");
    expect(adminHtml).toContain("Account &amp; AI Key");

    const memberHtml = renderToStaticMarkup(
      createElement(TopStudioBar, {
        ...baseProps,
        authUser: {
          id: 2,
          email: "friend@example.com",
          display_name: "Friend",
          role: "member",
        },
      })
    );
    expect(memberHtml).toContain("Account &amp; AI Key");
    expect(memberHtml).not.toContain(">Admin<");
  });

  it("sends structured multiuser auth, BYOK, account delete & admin requests", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({
          auth_mode: "multiuser",
          authenticated: true,
          user: {
            id: 1,
            email: "owner@chesscoach.app",
            display_name: "Owner",
            role: "admin",
          },
        })
      )
      .mockResolvedValueOnce(jsonResponse({ ok: true, message: "Received." }))
      .mockResolvedValueOnce(
        jsonResponse({
          auth_mode: "multiuser",
          authenticated: true,
          auto_linked_username: "FriendGM",
          auto_link_note: null,
        })
      )
      .mockResolvedValueOnce(jsonResponse({ ok: true, message: "Sent." }))
      .mockResolvedValueOnce(
        jsonResponse({
          byok_enabled: true,
          has_byok: true,
          byok_provider: "gemini",
          byok_key_hint: "...8888",
          byok_base_url: null,
          byok_model: null,
          shared_ai_available: true,
          is_unlimited: true,
          daily_quota: null,
          used_today: 0,
          remaining_today: null,
        })
      )
      .mockResolvedValueOnce(
        jsonResponse({
          request: {
            id: 7,
            email: "friend@example.com",
            chesscom_username: "FriendGM",
            note: null,
            status: "approved",
            created_at: "2026-12-20T00:00:00Z",
            reviewed_at: "2026-12-20T00:05:00Z",
          },
          invite_url: "https://chesscoach.app/invite?token=abc",
          email_sent: true,
          email_error: null,
        })
      )
      .mockResolvedValueOnce(jsonResponse({ ok: true, message: "Deleted." }));

    vi.stubGlobal("fetch", fetchMock);

    await login("secret123", "owner@chesscoach.app");
    await requestInvite({
      email: "friend@example.com",
      chesscom_username: "FriendGM",
    });
    await acceptInvite({ token: "a".repeat(24), password: "password8" });
    await forgotPassword("friend@example.com");
    const byok = await saveUserByok({
      provider: "gemini",
      api_key: "AIzaSecret8888",
    });
    const approved = await approveAdminInviteRequest(7);
    await deleteMyAccount("password8");

    expect(byok.byok_key_hint).toBe("...8888");
    expect(approved.email_sent).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(7);
  });
});
