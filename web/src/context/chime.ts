/** A short two-tone chime for new notifications (Web Audio; no sound file). Browsers only allow audio after
 *  a user gesture, so `unlockAudio` resumes the context on the first click / key press. Mute is a
 *  per-browser setting. */

const KEY = "nifty.sound";
const MIN_GAP_MS = 2000; // several pop-ups at once ring once

let ctx: AudioContext | null = null;
let lastAt = -Infinity;

export function soundOn(): boolean {
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}

export function setSoundOn(on: boolean): void {
  try {
    localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    /* storage blocked: stays on for this page */
  }
}

/** True when a chime at `now` (ms) is not within MIN_GAP_MS of the previous one. */
export const shouldRing = (now: number, last: number): boolean => now - last >= MIN_GAP_MS;

function audio(): AudioContext | null {
  if (ctx) return ctx;
  const AC = (globalThis as { AudioContext?: typeof AudioContext }).AudioContext;
  if (!AC) return null;
  ctx = new AC();
  return ctx;
}

/** Call once at start: the first click or key press unlocks audio for the page. */
export function unlockAudio(): void {
  if (typeof document === "undefined") return;
  const go = () => {
    void audio()?.resume();
    document.removeEventListener("pointerdown", go);
    document.removeEventListener("keydown", go);
  };
  document.addEventListener("pointerdown", go);
  document.addEventListener("keydown", go);
}

export function chime(now: number = Date.now()): void {
  if (!soundOn() || !shouldRing(now, lastAt)) return;
  const ac = audio();
  if (!ac || ac.state !== "running") return;
  lastAt = now;
  const t0 = ac.currentTime;
  for (const [freq, at] of [[880, 0], [1320, 0.16]] as const) {
    const osc = ac.createOscillator();
    const g = ac.createGain();
    osc.type = "sine";
    osc.frequency.value = freq;
    g.gain.setValueAtTime(0.0001, t0 + at);
    g.gain.exponentialRampToValueAtTime(0.25, t0 + at + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + at + 0.35);
    osc.connect(g).connect(ac.destination);
    osc.start(t0 + at);
    osc.stop(t0 + at + 0.4);
  }
}
