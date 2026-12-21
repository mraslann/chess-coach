/**
 * Defense-in-depth validators for external Chess.com and Lichess links rendered in <a href=...>.
 * Rejects javascript:, data:, http:, credentialed URLs, and unknown hosts.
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

export function safeLichessHref(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:") return null;
    if (parsed.username || parsed.password) return null;
    const host = parsed.hostname.toLowerCase();
    if (host !== "lichess.org") return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

export function safeExternalGameHref(
  raw: string | null | undefined
): string | null {
  return safeChessComHref(raw) ?? safeLichessHref(raw);
}
