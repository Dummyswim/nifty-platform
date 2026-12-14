export interface Track { key: string; lastAt: number }

/** Pop-up decision: silent baseline, then fire on a changed key once the cool-down has passed. */
export function step(prev: Track | undefined, key: string, t: number, cooldownS = 300): { track: Track | undefined; fire: boolean } {
  if (!prev) return { track: { key, lastAt: t }, fire: false };
  if (key !== prev.key && t - prev.lastAt >= cooldownS) return { track: { key, lastAt: t }, fire: true };
  return { track: prev, fire: false };
}
