/**
 * Subtle, zero-dependency Web Audio API wooden chess move sounds.
 * Never throws in SSR/headless environments and respects user mute preference.
 */

const SOUND_STORAGE_KEY = "chesscoach.soundEnabled";

let sharedCtx: AudioContext | null = null;

function getAudioContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext })
      .webkitAudioContext;
  if (!Ctor) return null;
  if (!sharedCtx) {
    try {
      sharedCtx = new Ctor();
    } catch {
      return null;
    }
  }
  if (sharedCtx.state === "suspended") {
    void sharedCtx.resume().catch(() => {});
  }
  return sharedCtx;
}

export function loadSoundEnabled(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const raw = window.localStorage.getItem(SOUND_STORAGE_KEY);
    return raw === null ? true : raw === "true";
  } catch {
    return true;
  }
}

export function saveSoundEnabled(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(SOUND_STORAGE_KEY, enabled ? "true" : "false");
  } catch {
    // Ignore storage quota / private mode errors
  }
}

function playWoodTap(
  ctx: AudioContext,
  startOffsetSec: number,
  freqHz: number,
  gainPeak: number,
  durationSec: number
): void {
  const now = ctx.currentTime + startOffsetSec;

  // Warm wooden body thump
  const osc = ctx.createOscillator();
  const oscGain = ctx.createGain();
  osc.type = "triangle";
  osc.frequency.setValueAtTime(freqHz, now);
  osc.frequency.exponentialRampToValueAtTime(freqHz * 0.42, now + durationSec);

  oscGain.gain.setValueAtTime(0.0001, now);
  oscGain.gain.linearRampToValueAtTime(gainPeak, now + 0.005);
  oscGain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);

  osc.connect(oscGain);
  oscGain.connect(ctx.destination);
  osc.start(now);
  osc.stop(now + durationSec + 0.01);

  // Short filtered click transient
  const sampleCount = Math.max(1, Math.floor(ctx.sampleRate * 0.018));
  const noiseBuffer = ctx.createBuffer(1, sampleCount, ctx.sampleRate);
  const data = noiseBuffer.getChannelData(0);
  for (let i = 0; i < sampleCount; i += 1) {
    data[i] = (Math.random() * 2 - 1) * (1 - i / sampleCount);
  }
  const noise = ctx.createBufferSource();
  noise.buffer = noiseBuffer;

  const filter = ctx.createBiquadFilter();
  filter.type = "bandpass";
  filter.frequency.setValueAtTime(freqHz * 3.2, now);
  filter.Q.setValueAtTime(1.4, now);

  const noiseGain = ctx.createGain();
  noiseGain.gain.setValueAtTime(gainPeak * 0.45, now);
  noiseGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.02);

  noise.connect(filter);
  filter.connect(noiseGain);
  noiseGain.connect(ctx.destination);
  noise.start(now);
}

export function playChessMoveSound(san: string | null | undefined): void {
  const ctx = getAudioContext();
  if (!ctx || !san) return;

  const trimmed = san.trim();
  const isMate = trimmed.endsWith("#");
  const isCheck = trimmed.endsWith("+");
  const isCapture = trimmed.includes("x");
  const isCastle = trimmed.startsWith("O-O");

  try {
    if (isMate) {
      playWoodTap(ctx, 0, 210, 0.16, 0.09);
      playWoodTap(ctx, 0.07, 440, 0.08, 0.14);
      return;
    }
    if (isCastle) {
      playWoodTap(ctx, 0, 240, 0.11, 0.055);
      playWoodTap(ctx, 0.065, 290, 0.11, 0.055);
      return;
    }
    if (isCapture) {
      playWoodTap(ctx, 0, 175, 0.15, 0.07);
    } else {
      playWoodTap(ctx, 0, 260, 0.11, 0.055);
    }
    if (isCheck) {
      playWoodTap(ctx, 0.03, 520, 0.065, 0.08);
    }
  } catch {
    // Ignore Web Audio runtime errors
  }
}
