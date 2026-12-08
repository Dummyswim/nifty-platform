import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api/client";
import type { DrawingData, DrawingKind, DrawingOut, InstrumentOut } from "../api/schemas";
import { ContextBox, ContextToggle, RulePopupsToggle } from "../context/ContextBox";
import { boxView, contextDate } from "../context/pick";
import { optionLine, pickTrend, useMarketState } from "../context/state";
import { useMarketContext } from "../context/useMarketContext";
import { EnginePanel } from "../indicators/EnginePanel";
import { IndicatorPanel } from "../indicators/IndicatorPanel";
import { useIndicators } from "../indicators/useIndicators";
import { useNvsTrendAlerts } from "../indicators/useNvsTrendAlerts";
import { useZoneAlerts } from "../indicators/useZoneAlerts";
import type { OHLC } from "../indicators/openingRange";
import { OR_TFS, useOpeningRange } from "../indicators/useOpeningRange";
import { OpeningRangeToggle } from "../indicators/OpeningRangeToggle";
import { SuggestBadge, SuggestToggle } from "../options/SuggestBadge";
import { PREF as BUY_HINT_PREF } from "../options/suggest";
import { canWriteIndicators, underlyingOf, useUnderlyings, useUnderlyingsState } from "../underlyings";
import { banner } from "../live/messages";
import { useLiveStream } from "../live/useLiveStream";
import { withForming } from "../overlay/layers";
import { useReplay } from "../replay/store";
import { useUi } from "../store";
import { ChartView, type Tool } from "./ChartView";
import type { Quote } from "./quote";
import type { PaneState } from "./layout";
import { optionSide, paneNote } from "./optionPane";

export interface ChartPaneProps {
  index: number;
  pane: PaneState;
  active: boolean;
  live: boolean;
  tool: Tool;
  onActivate: () => void;
  onToolDone: () => void;
  /** only the active pane reports its bar times (replay bar) */
  onTimes?: (t: number[]) => void;
  /** only the active pane reports its quote (toolbar price tag) */
  onQuote?: (q: Quote | null) => void;
  /** where the active pane renders its Indicators sidebar / engine cards / live banner (null = hidden) */
  sidebarSlot: HTMLElement | null;
  cardsSlot: HTMLElement | null;
  bannerSlot: HTMLElement | null;
}


/** One chart: its own instrument, timeframe, drawings, indicators and live stream. */
export function ChartPane(p: ChartPaneProps) {
  const { symbol, tf } = p.pane;
  const focus = useUi((s) => s.focus);
  const cursor = useReplay((r) => r.cursor);
  const instruments = useQuery({ queryKey: ["instruments"], queryFn: () => api<InstrumentOut[]>("/instruments") });
  const inst = instruments.data?.find((i) => i.tradingsymbol === symbol || i.instrument_id === symbol);
  const iid = inst?.instrument_id;
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<Record<string, unknown>>("/prefs") });
  const niftyIndex = p.pane.kind === "index" && inst?.tradingsymbol === "NIFTY 50";
  const ctxIv = prefs.data?.["context.show_iv"] !== false;
  const ctxOi = prefs.data?.["context.show_oi"] !== false;
  const showIv = niftyIndex && ctxIv;
  const showOi = niftyIndex && ctxOi;
  // a NIFTY option pane gets one line: NIFTY's state and this option's IV
  const optSide = p.pane.kind === "option" ? optionSide(inst?.instrument_type, symbol) : null;
  const optLine = !!optSide && (p.pane.underlying ?? inst?.underlying) === "NIFTY" && (ctxIv || ctxOi);
  const [lastBarT, setLastBarT] = useState<number | null>(null);
  const istDate = contextDate(p.live, cursor, lastBarT);
  const mctxIv = useMarketContext("NIFTY", p.live, istDate, "iv", showIv || (optLine && ctxIv));
  const mctxOi = useMarketContext("NIFTY", p.live, istDate, "oi", showOi || (optLine && !ctxIv));
  const mstate = useMarketState(p.live, istDate, [...(ctxIv ? ["iv" as const] : []), ...(ctxOi ? ["oi" as const] : [])], showIv || showOi || optLine);
  const [ver, setVer] = useState(0); // bumped by the stream when engine outputs changed
  // option contracts: the collector runs no engines for them, so Live re-runs the History path per finalized bar
  const [finalized, setFinalized] = useState(0);
  const isOption = p.pane.kind === "option";
  const underlyings = useUnderlyings();
  const uState = useUnderlyingsState();
  const writable = canWriteIndicators(uState.loaded, isOption, !!inst);
  const ind = useIndicators(symbol, tf, p.live && iid && !isOption ? { source: `live:${iid}`, version: ver } : null, isOption ? finalized : 0, underlyingOf(p.pane, underlyings, inst), writable);
  const [nBars, setNBars] = useState(-1);
  const myFocus = focus && focus.pane === p.index ? focus : null;
  const sub = useLiveStream({ instrument: symbol, timeframe: tf, engines: ind.enabledIds, enabled: p.live });
  useEffect(() => setVer(sub.version), [sub.version]);
  useEffect(() => {
    if (isOption && sub.bars && !sub.bars.provisional) setFinalized((n) => n + 1);
  }, [isOption, sub.bars]);
  // the replay bar steps the active pane's bars: hand them over whenever this pane becomes active
  const onTimes = p.onTimes;
  const lastTimes = useRef<number[]>([]);
  const reportTimes = (t: number[]) => { lastTimes.current = t; setNBars(t.length); setLastBarT(t.length ? t[t.length - 1] : null); onTimes?.(t); };
  useEffect(() => { if (p.active) onTimes?.(lastTimes.current); }, [p.active, onTimes]);
  const onQuote = p.onQuote;
  const lastQuoteRef = useRef<Quote | null>(null);
  const reportQuote = (q: Quote | null) => { lastQuoteRef.current = q; onQuote?.(q); };
  useEffect(() => { if (p.active) onQuote?.(lastQuoteRef.current); }, [p.active, onQuote]);
  // "get ready" pop-ups on Balu Zone taps: the active index pane on 3m and up (1m taps are too frequent), Live or
  // replay while playing
  const playing = useReplay((r) => r.playing);
  const [bars, setBars] = useState<OHLC | null>(null);
  const baluOn = !!ind.plotsById["pine.balu_zone"];
  useZoneAlerts({ on: p.active && p.pane.kind === "index" && tf !== "1m" && baluOn && (p.live || playing), bars, plots: ind.plotsById["pine.balu_zone"], tf, symbol, live: p.live, cursor });
  // NVS 5m signals judged by the 50-day trend (as tested): the active 5m index pane with NVS on
  useNvsTrendAlerts({
    on: p.active && p.pane.kind === "index" && tf === "5m" && !!ind.plotsById["pine.nvs_scalper"] && (p.live || playing),
    bars, events: ind.eventsById["pine.nvs_scalper"], plots: ind.plotsById["pine.nvs_scalper"], symbol, live: p.live, cursor,
  });
  // opening-range lines (index panes, 1m-15m) and 15m breakout pop-ups on the active pane
  const orOn = p.pane.kind === "index" && OR_TFS.includes(tf) && prefs.data?.["chart.show_or"] !== false;
  const orEls = useOpeningRange({ on: orOn, alerts: p.active && (p.live || playing), bars, tf, symbol, live: p.live, cursor });
  // "what to buy" badge on the latest NVS / Balu signal (index panes, Live: it quotes today's option price)
  const hintOn = p.live && p.pane.kind === "index" && prefs.data?.[BUY_HINT_PREF] !== false;
  const overlays = useMemo(() => [...ind.overlays, ...orEls, ...(myFocus?.extra ?? [])], [ind.overlays, orEls, myFocus]);
  const livePlots = useMemo(() => withForming(ind.layers, p.live ? sub.forming : null), [ind.layers, sub.forming, p.live]);
  const note = nBars < 0 ? null : paneNote(p.pane.kind, nBars);
  const bn = banner(sub.state, sub.socket);

  const qc = useQueryClient();
  const key = ["drawings", symbol];
  const drawings = useQuery({ queryKey: key, queryFn: () => api<DrawingOut[]>(`/drawings?symbol=${encodeURIComponent(symbol)}`) });
  const create = useMutation({
    mutationFn: (v: { kind: DrawingKind; data: DrawingData }) => api<DrawingOut>("/drawings", { body: { symbol, kind: v.kind, data: v.data } }),
    onSuccess: (d) => qc.setQueryData<DrawingOut[]>(key, (old) => [...(old ?? []), d]),
  });
  const update = useMutation({
    mutationFn: (v: { id: string; data: DrawingData }) => api(`/drawings/${v.id}`, { method: "PUT", body: v.data }),
    onMutate: (v) => qc.setQueryData<DrawingOut[]>(key, (old) => (old ?? []).map((d) => (d.id === v.id ? { ...d, data: v.data } : d))),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/drawings/${id}`, { method: "DELETE" }),
    onMutate: (id) => qc.setQueryData<DrawingOut[]>(key, (old) => (old ?? []).filter((d) => d.id !== id)),
  });

  return (
    <div className={`pane ${p.active ? "active" : ""}`} data-testid="pane" data-active={p.active} data-index={p.index} onPointerDownCapture={p.onActivate}>
      <ChartView
        symbol={symbol}
        tf={tf}
        tool={p.active ? p.tool : "select"}
        drawings={drawings.data ?? []}
        onCreate={(kind, data) => create.mutate({ kind, data })}
        onUpdate={(id, data) => update.mutate({ id, data })}
        onDelete={(id) => remove.mutate(id)}
        onToolDone={p.onToolDone}
        plots={livePlots}
        candleColors={ind.candleColors}
        overlays={overlays}
        overlayColors={ind.colors}
        cursor={cursor}
        focus={myFocus}
        onTimes={reportTimes}
        onBars={setBars}
        onQuote={reportQuote}
        title={p.pane.label}
        liveBars={p.live ? sub.bars : null}
        syncIndex={p.index}
        keysEnabled={p.active}
      />
      {(showIv || showOi) && (
        <ContextBox
          key={p.index}
          paneIndex={p.index}
          cursor={cursor}
          trend={mstate}
          rules={[
            ...(showIv ? [{ writing: "iv" as const, ...mctxIv }] : []),
            ...(showOi ? [{ writing: "oi" as const, ...mctxOi }] : []),
          ]}
        />
      )}
      {optLine && optSide && (() => {
        const ts = mstate.data && !mstate.error ? pickTrend(mstate.data.series, cursor) : null;
        const c = ctxIv ? mctxIv : mctxOi;
        const cs = boxView(c.data, cursor, c.error).state;
        const line = optionLine(ts, optSide, optSide === "CE" ? cs?.ce : cs?.pe);
        return line && <div className="context-box ctx-state" data-testid="option-context" data-state={ts?.state}>{line}</div>;
      })()}
      <SuggestBadge on={hintOn} underlying={underlyingOf(p.pane, underlyings, inst)?.name ?? "NIFTY"} nvs={ind.eventsById["pine.nvs_scalper"]} balu={ind.eventsById["pine.balu_zone"]} v3={ind.eventsById["research.balu_v3"]} />
      {note && <div className="pane-note" data-testid="pane-note">{p.pane.label ?? symbol}: {note}. Option charts show only what the live collector recorded.</div>}
      {p.active && p.live && p.bannerSlot && createPortal(
        <div className={`banner ${bn.level}`} role="status" data-testid="live-banner" data-state={sub.state ?? ""}>
          {bn.text}
          {bn.connectKite && <button className="ghost" onClick={() => useUi.getState().set({ page: "settings" })}>Connect Kite</button>}
        </div>,
        p.bannerSlot,
      )}
      {p.active && p.sidebarSlot && createPortal(
        <div className="side">
          {niftyIndex && <><ContextToggle writing="iv" /><ContextToggle writing="oi" /><RulePopupsToggle /></>}
          {p.pane.kind === "index" && <><OpeningRangeToggle /><SuggestToggle /></>}
          <IndicatorPanel engines={ind.engines} state={ind.state} status={ind.status} update={ind.update} writable={writable} failed={uState.failed} />
        </div>,
        p.sidebarSlot,
      )}
      {p.active && p.cardsSlot && createPortal(
        ind.panels.map((x) => <EnginePanel key={x.engine.id} id={x.engine.id} panel={x.panel} atEnd={cursor === null} />),
        p.cardsSlot,
      )}
    </div>
  );
}
