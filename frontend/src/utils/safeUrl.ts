/**
 * Defense-in-depth validator for external Chess.com links rendered in <a href=...>.
 * Rejects javascript:, data:, http:, credentialed URLs, and non-Chess.com hosts.
 */
export function safeChessComHref(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:") return null;
    if (parsed.username || parsed.password) return null;
    const host = parsed.hostname.toLowerCase();
    if (host !== "chess.com" && !host.endsWith(".chess.com")) return null;
    return parsed.toString();
  } catch {
    return null;
  }
}
