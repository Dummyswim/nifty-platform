import type { ReactNode } from "react";
import type { Tool } from "./ChartView";
import { IconHLine, IconRect, IconSelect, IconText, IconTrend } from "./icons";

const TOOLS: { id: Tool; label: string; icon: ReactNode }[] = [
  { id: "select", label: "Select", icon: <IconSelect /> },
  { id: "trendline", label: "Trend line", icon: <IconTrend /> },
  { id: "hline", label: "Horizontal line", icon: <IconHLine /> },
  { id: "rect", label: "Rectangle", icon: <IconRect /> },
  { id: "text", label: "Text", icon: <IconText /> },
];

export function ToolRail({ tool, onTool, open, onOpen }: { tool: Tool; onTool: (t: Tool) => void; open: boolean; onOpen: (o: boolean) => void }) {
  if (!open) {
    return <button className="rail-strip" data-testid="rail-open" aria-label="Show drawing tools" title="Show drawing tools" onClick={() => onOpen(true)}>›</button>;
  }
  return (
    <nav className="tool-rail" data-testid="tool-rail" aria-label="Drawing tools">
      {TOOLS.map((t) => (
        <button key={t.id} className={t.id === tool ? "on" : ""} aria-pressed={t.id === tool} aria-label={t.label} title={t.label} data-tool={t.id} onClick={() => onTool(t.id)}>
          {t.icon}
        </button>
      ))}
      <button className="rail-close" data-testid="rail-close" aria-label="Hide drawing tools" onClick={() => onOpen(false)}>‹</button>
    </nav>
  );
}
