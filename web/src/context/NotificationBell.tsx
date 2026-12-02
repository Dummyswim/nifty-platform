import { useState } from "react";
import { setSoundOn, soundOn } from "./chime";
import { sortedNotes, useNotes } from "./notifications";

const IST_DAY = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short" });

/** Header bell: count of notifications not yet seen; opens a drawer of past pop-ups, newest first. */
export function NotificationBell() {
  const { items, unseen, remove, clear, markSeen } = useNotes();
  const [open, setOpen] = useState(false);
  const [sound, setSound] = useState(soundOn);
  const toggle = () => { setOpen(!open); markSeen(); };
  return (
    <>
      <button className="ghost notif-bell" data-testid="notif-bell" aria-label="Notifications" aria-expanded={open} onClick={toggle}>
        🔔{unseen > 0 && <span className="notif-count" data-testid="notif-count">{unseen > 99 ? "99+" : unseen}</span>}
      </button>
      {open && (
        <aside className="drawer notif-drawer" data-testid="notif-drawer" aria-label="Notifications">
          <header>
            <strong>Notifications</strong>
            <span>
              <button className="ghost" data-testid="notif-sound" aria-pressed={sound} title={sound ? "Sound on: click to mute" : "Muted: click for a chime on new notifications"}
                onClick={() => { setSoundOn(!sound); setSound(!sound); }}>{sound ? "🔊" : "🔇"}</button>
              <button className="ghost" data-testid="notif-clear-all" disabled={!items.length} onClick={clear}>Clear all</button>
              <button className="ghost" aria-label="Close notifications" onClick={() => setOpen(false)}>✕</button>
            </span>
          </header>
          {items.length === 0 && <p className="muted" data-testid="notif-empty">No notifications.</p>}
          {sortedNotes(items).map((n) => (
            <div key={n.id} className="ctx-alert notif-item" data-testid="notif-item" data-rule={n.rule} data-level={n.level}>
              <div className="ctx-alert-head">
                <strong>{n.title}</strong>
                <button className="ghost" aria-label="Remove notification" title="Remove" onClick={() => remove(n.id)}>✕</button>
              </div>
              <div>{n.body}</div>
              <div className="muted notif-meta">{IST_DAY.format(new Date(n.t * 1000))}{n.replay ? " · Replay" : ""}</div>
            </div>
          ))}
        </aside>
      )}
    </>
  );
}
