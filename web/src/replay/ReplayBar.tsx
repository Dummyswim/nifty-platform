import { useEffect, useState } from "react";
import type { Tf } from "../chart/geometry";
import { IconPause, IconPlay, IconStepBack, IconStepFwd } from "../chart/icons";
import { SPEEDS, type Speed, cursorAtIndex, indexOfCursor, istToEpoch, jumpCursor, stepCursor, stepStart, tickMs } from "./logic";
import { useReplay } from "./store";

const IST_FMT = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false,
});

export function ReplayBar({ times, tf }: { times: number[]; tf: Tf }) {
  const { open, cursor, playing, speed, set, exit } = useReplay();
  const [jump, setJump] = useState("");

  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => {
      const { cursor: c } = useReplay.getState();
      const next = stepCursor(times, tf, c ?? stepStart(times, tf), 1);
      if (next === null) set({ cursor: null, playing: false });
      else set({ cursor: next });
    }, tickMs(speed));
    return () => clearInterval(id);
  }, [playing, speed, times, tf, set]);

  if (!open) return null;

  const step = (dir: 1 | -1) => set({ cursor: stepCursor(times, tf, cursor, dir), playing: false });
  const idx = indexOfCursor(times, tf, cursor);
  const t = times[idx];
  return (
    <div className="replay-bar" data-testid="replay-bar" role="group" aria-label="Replay">
      <span className="badge" data-testid="replay-badge">REPLAY</span>
      <button onClick={() => step(-1)} aria-label="Step back" title="Step back" disabled={times.length === 0}><IconStepBack /></button>
      <button
        onClick={() => set({ playing: !playing, cursor: cursor ?? (playing ? null : stepStart(times, tf)) })}
        aria-label={playing ? "Pause" : "Play"}
        title={playing ? "Pause" : "Play"}
        disabled={times.length === 0}
      >
        {playing ? <IconPause /> : <IconPlay />}
      </button>
      <button onClick={() => step(1)} aria-label="Step forward" title="Step forward" disabled={times.length === 0}><IconStepFwd /></button>
      <select value={speed} onChange={(e) => set({ speed: Number(e.target.value) as Speed })} aria-label="Speed">
        {SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}
      </select>
      <input
        type="range" aria-label="Replay position" min={0} max={Math.max(times.length - 1, 0)} value={Math.max(idx, 0)}
        onChange={(e) => set({ cursor: cursorAtIndex(times, tf, Number(e.target.value)), playing: false })}
      />
      <span className="muted" data-testid="replay-time">{t === undefined ? "" : IST_FMT.format(new Date(t * 1000)) + " IST"}</span>
      <input type="datetime-local" value={jump} onChange={(e) => setJump(e.target.value)} aria-label="Jump to (IST)" />
      <button onClick={() => jump && set({ cursor: jumpCursor(times, tf, istToEpoch(jump)), playing: false })} disabled={!jump}>Go</button>
      <button className="ghost" onClick={exit}>Exit replay</button>
    </div>
  );
}
