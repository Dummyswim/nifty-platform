const KEY = "nifty.draw.open";

export function readRailOpen(storage: Pick<Storage, "getItem"> = localStorage): boolean {
  try { return storage.getItem(KEY) === "1"; } catch { return false; }
}

export function writeRailOpen(open: boolean, storage: Pick<Storage, "setItem"> = localStorage): void {
  try { storage.setItem(KEY, open ? "1" : "0"); } catch { /* private mode */ }
}
