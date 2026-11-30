import type { ReactNode } from "react";

const Svg = ({ children }: { children: ReactNode }) => (
  <svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {children}
  </svg>
);

export const IconSelect = () => <Svg><path d="M4 3l9 6-4 1-2 4z" /></Svg>;
export const IconTrend = () => <Svg><path d="M3 14L15 4" /><circle cx="3" cy="14" r="1.5" /><circle cx="15" cy="4" r="1.5" /></Svg>;
export const IconHLine = () => <Svg><path d="M2 9h14" /></Svg>;
export const IconRect = () => <Svg><rect x="3" y="4" width="12" height="10" rx="1" /></Svg>;
export const IconText = () => <Svg><path d="M4 4h10M9 4v10M7 14h4" /></Svg>;
export const IconPlay = () => <Svg><path d="M5 3l10 6-10 6z" /></Svg>;
export const IconPause = () => <Svg><path d="M6 3v12M12 3v12" /></Svg>;
export const IconStepBack = () => <Svg><path d="M4 3v12M15 3L7 9l8 6z" /></Svg>;
export const IconStepFwd = () => <Svg><path d="M14 3v12M3 3l8 6-8 6z" /></Svg>;
export const IconReplay = () => <Svg><path d="M3 9a6 6 0 1 0 2-4.5M3 3v3h3" /><path d="M8 7l3.5 2L8 11z" /></Svg>;
export const IconLayout1 = () => <Svg><rect x="3" y="3" width="12" height="12" rx="1" /></Svg>;
export const IconLayout2 = () => <Svg><rect x="3" y="3" width="12" height="12" rx="1" /><path d="M9 3v12" /></Svg>;
export const IconLayout3 = () => <Svg><rect x="3" y="3" width="12" height="12" rx="1" /><path d="M9 3v12M9 9h6" /></Svg>;
export const IconIndicators = () => <Svg><path d="M2 12l4-5 3 3 5-6" /></Svg>;
