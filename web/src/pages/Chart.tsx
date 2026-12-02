import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { InstrumentOut } from "../api/schemas";
import { ChartPane } from "../chart/ChartPane";
import { ContextAlerts, PopupStack } from "../context/ContextAlerts";
import type { Tool } from "../chart/ChartView";
import { TF_LABEL, type Tf } from "../chart/geometry";
import { type ChartLayout, type LayoutN, type PaneState, type Sizes, fromPrefs, pickPatch, setLayoutN, toPrefs, updatePane } from "../chart/layout";
import type { Quote } from "../chart/quote";
import { SplitLayout } from "../chart/SplitLayout";
import { OptionPicker } from "../chart/OptionPicker";
import { readRailOpen, writeRailOpen } from "../chart/railPref";
import { ToolRail } from "../chart/ToolRail";
import { IconIndicators, IconLayout1, IconLayout2, IconLayout3, IconReplay } from "../chart/icons";
import { stepStart } from "../replay/logic";
import { ReplayBar } from "../replay/ReplayBar";
import { useReplay } from "../replay/store";
import { activePane, useUi } from "../store";
import { underlyingOf, useUnderlyings } from "../underlyings";

const MAIN_TFS: Tf[] = ["1m", "3m", "5m", "15m", "1h", "1d"];
const MORE_TFS: Tf[] = ["10m", "30m"];
const LAYOUT_ICON = { 1: IconLayout1, 2: IconLayout2, 3: IconLayout3 } as const;
const OPTION = "__option__"; // symbol-select entry that opens the option picker

export function Chart() {
  const { chart, restored, set, setChart } = useUi();
  const replayOpen = useReplay((s) => s.open);
  const { symbol, tf } = activePane({ chart });
  const [live, setLive] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);
  // indicator settings live in a sidebar next to the chart (never over the candles); remembered per browser
  const [showInd, setShowInd] = useState(() => { try { return localStorage.getItem("nifty.indicators.open") !== "0"; } catch { return true; } });
  const toggleInd = () => setShowInd((v) => { try { localStorage.setItem("nifty.indicators.open", v ? "0" : "1"); } catch { /* private mode */ } return !v; });
  const instruments = useQuery({ queryKey: ["instruments"], queryFn: () => api<InstrumentOut[]>("/instruments") });
  const [times, setTimes] = useState<number[]>([]);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [railOpen, setRailOpen] = useState(() => readRailOpen());
  const openRail = (o: boolean) => { setRailOpen(o); writeRailOpen(o); if (!o) setTool("select"); }; // hiding the rail must not leave a tool armed
  const [picking, setPicking] = useState(false);
  const pane = activePane({ chart });
  const underlyings = useUnderlyings();
  // portal targets for the active pane's sidebar, engine cards and live banner
  const [sidebarSlot, setSidebarSlot] = useState<HTMLElement | null>(null);
  const [cardsSlot, setCardsSlot] = useState<HTMLElement | null>(null);
  const [bannerSlot, setBannerSlot] = useState<HTMLElement | null>(null);

  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<Record<string, unknown>>("/prefs") });

  // restore the last layout (or the old single symbol / timeframe) once
  useEffect(() => {
    if (restored || !prefs.isSuccess) return;
    set({ restored: true, chart: fromPrefs(prefs.data["chart_layout"], prefs.data["chart"], { symbol, tf }) });
  }, [prefs.isSuccess, prefs.data, restored, set, symbol, tf]);

  const savePrefs = (l: ChartLayout) => {
    const p = toPrefs(l);
    void api(`/prefs/chart_layout`, { method: "PUT", body: { value: p.chart_layout } });
    void api(`/prefs/chart`, { method: "PUT", body: { value: p.chart } });
  };
  const startReplay = () => {
    if (useReplay.getState().open) return;
    if (live) setLive(false);
    useReplay.getState().set({ open: true, playing: false, cursor: stepStart(times, tf) });
  };
  const pick = (next: Partial<{ symbol: string; tf: Tf }>) => {
    const l = updatePane(chart, chart.active, pickPatch(next));
    setChart(l);
    savePrefs(l);
  };

  const setLayout = (n: LayoutN) => {
    const l = setLayoutN(chart, n);
    setChart(l);
    savePrefs(l);
  };
  // read the latest layout from the store: drag events arrive faster than re-renders
  const onSizes = (sizes: Sizes, done: boolean) => {
    const l = { ...useUi.getState().chart, sizes };
    setChart(l);
    if (done) savePrefs(l);
  };

  // when a trading symbol is ambiguous (csv and kite NIFTY 50) the options carry instrument ids
  const ambiguous = (instruments.data ?? []).filter((x) => x.tradingsymbol === symbol);
  const selectValue = ambiguous.length > 1 ? ambiguous[0]!.instrument_id : symbol;
  useEffect(() => {
    if (!moreOpen) return;
    const down = (e: MouseEvent) => { if (!moreRef.current?.contains(e.target as Node)) setMoreOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setMoreOpen(false); };
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [moreOpen]);
  const ready = restored || prefs.isError;
  // one pop-up stack however many panes show the NIFTY 50 index (same lookup as ChartPane)
  const nifty = chart.panes.some((p) => p.kind === "index" && instruments.data?.find((i) => i.tradingsymbol === p.symbol || i.instrument_id === p.symbol)?.tradingsymbol === "NIFTY 50");
  return (
    <div className="chart-page">
      <div className="toolbar" role="toolbar" aria-label="Chart controls">
        <select value={pane.kind === "option" ? pane.symbol : selectValue} aria-label="Symbol"
          onChange={(e) => (e.target.value === OPTION ? setPicking(true) : pick({ symbol: e.target.value }))}>
          {pane.kind === "option" && <option value={pane.symbol}>{pane.label ?? pane.symbol}</option>}
          {(instruments.data ?? [{ tradingsymbol: symbol, instrument_id: symbol } as InstrumentOut]).map((i) => {
            const dup = (instruments.data ?? []).filter((x) => x.tradingsymbol === i.tradingsymbol).length > 1;
            return (
              <option key={i.instrument_id} value={dup ? i.instrument_id : i.tradingsymbol}>
                {dup ? i.instrument_id : i.tradingsymbol}
              </option>
            );
          })}
          <option value={OPTION}>Option…</option>
        </select>
        <span className="quote" data-testid="quote">
          {quote ? quote.last.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : <span className="muted">—</span>}
          {quote && quote.change !== null && quote.pct !== null && (
              <span className={quote.change >= 0 ? "up" : "down"} data-testid="quote-change">
                {" "}{quote.change >= 0 ? "+" : "-"}{Math.abs(quote.change).toFixed(2)} ({quote.pct >= 0 ? "+" : "-"}{Math.abs(quote.pct).toFixed(2)}%)
              </span>
          )}
        </span>
        <span className="sep" aria-hidden="true" />
        <div className="seg" role="group" aria-label="Timeframe">
          {MAIN_TFS.map((t) => (
            <button key={t} className={t === tf ? "on" : ""} aria-pressed={t === tf} data-tf={t} onClick={() => pick({ tf: t })}>
              {TF_LABEL[t]}
            </button>
          ))}
          <div className="more" ref={moreRef}>
            <button className={MORE_TFS.includes(tf) ? "on" : ""} data-testid="tf-more" aria-label="More timeframes" aria-expanded={moreOpen}
              onClick={() => setMoreOpen((o) => !o)}>
              {MORE_TFS.includes(tf) ? TF_LABEL[tf] : "⋯"}
            </button>
            {moreOpen && (
              <div className="more-pop">
                {MORE_TFS.map((t) => (
                  <button key={t} className={t === tf ? "on" : ""} aria-pressed={t === tf} data-tf={t} onClick={() => { pick({ tf: t }); setMoreOpen(false); }}>
                    {TF_LABEL[t]}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
        <span className="sep" aria-hidden="true" />
        <button className={showInd ? "on" : ""} aria-pressed={showInd} onClick={toggleInd} data-testid="toggle-indicators"><IconIndicators /> Indicators</button>
        <span className="spacer" />
        <button className={replayOpen ? "on" : ""} aria-pressed={replayOpen} data-testid="replay-open" aria-label="Start replay" title="Replay" disabled={times.length === 0} onClick={startReplay}>
          <IconReplay /> Replay
        </button>
        <div className="seg" role="group" aria-label="Mode">
          <button className={!live ? "on" : ""} aria-pressed={!live} onClick={() => setLive(false)} data-testid="mode-history">History</button>
          <button className={live ? "on" : ""} aria-pressed={live} onClick={() => { useReplay.getState().exit(); setLive(true); }} data-testid="mode-live"><span className={`live-dot${live ? " on" : ""}`} aria-hidden="true" />Live</button>
        </div>
        <div className="seg" role="group" aria-label="Layout">
          {([1, 2, 3] as const).map((n) => {
            const Icon = LAYOUT_ICON[n];
            const title = n === 1 ? "One chart" : n === 2 ? "Two charts side by side" : "Three charts: one large, two stacked";
            return (
              <button key={n} className={chart.layout === n ? "on" : ""} aria-pressed={chart.layout === n} data-testid={`layout-${n}`}
                title={title} aria-label={title} onClick={() => setLayout(n)}>
                <Icon />
              </button>
            );
          })}
        </div>
      </div>
      <div className="slot" ref={setBannerSlot} />
      <div className="chart-row">
        <ToolRail tool={tool} onTool={setTool} open={railOpen} onOpen={openRail} />
        <div className="cards" ref={setCardsSlot} />
        {ready && (
          <SplitLayout layout={chart.layout} sizes={chart.sizes} onSizes={onSizes}>
            {chart.panes.map((pane, i) => (
          <ChartPane
            key={i}
            index={i}
            pane={pane}
            active={i === chart.active}
            live={live}
            tool={tool}
            onActivate={() => { if (i !== chart.active) setChart({ ...chart, active: i }); }}
            onToolDone={() => setTool("select")}
            {...(i === chart.active ? { onTimes: setTimes, onQuote: setQuote } : {})}
            sidebarSlot={showInd ? sidebarSlot : null}
            cardsSlot={cardsSlot}
            bannerSlot={bannerSlot}
          />
            ))}
          </SplitLayout>
        )}
        <div className="slot" ref={setSidebarSlot} />
      </div>
      <ReplayBar times={times} tf={tf} />
      <ContextAlerts live={live} nifty={nifty} />
      <PopupStack />
      {picking && (
        <OptionPicker
          underlying={underlyingOf(pane, underlyings, instruments.data?.find((i) => i.tradingsymbol === symbol || i.instrument_id === symbol)).name}
          onClose={() => setPicking(false)}
          onPick={(id, label, underlying) => {
            setPicking(false);
            const l = updatePane(chart, chart.active, { symbol: id, kind: "option", label, underlying });
            setChart(l);
            savePrefs(l);
          }}
        />
      )}
    </div>
  );
}
