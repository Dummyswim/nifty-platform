/** TradingView-style "scroll to latest bar" button: shown while the newest drawn bar (logical index
 *  nBars - 1) lies right of the visible range. `rangeTo` = visible logical range end (null: none). */
export function latestOffscreen(rangeTo: number | null, nBars: number): boolean {
  return nBars > 0 && rangeTo !== null && rangeTo < nBars - 1;
}
