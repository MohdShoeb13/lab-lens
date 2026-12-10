/** Shared pieces of the "sample rack" design system (see index.css). */
import React from "react";

export type TabTheme = { cap: string; deep: string; tint: string };

/** Each tab owns one tube-cap color. */
export const TAB_THEME: Record<"ingest" | "trends" | "qa" | "telemetry", TabTheme> = {
  ingest: { cap: "#ff7eb6", deep: "#a8125f", tint: "#fff0f6" },
  trends: { cap: "#a98bff", deep: "#5636c9", tint: "#f4f0ff" },
  qa: { cap: "#7b93ff", deep: "#233fb3", tint: "#eef2ff" },
  telemetry: { cap: "#5fd4f4", deep: "#0b6683", tint: "#e9f9fd" },
};

/** Cap colors cycled across the sample rack. */
export const CAP_CYCLE = ["#ff7eb6", "#a98bff", "#7b93ff", "#5fd4f4"];

const FLAG: Record<string, { cls: string; icon: string }> = {
  normal: { cls: "pill pill-normal", icon: "●" },
  high: { cls: "pill pill-high", icon: "▲" },
  abnormal: { cls: "pill pill-high", icon: "▲" },
  low: { cls: "pill pill-low", icon: "▼" },
  borderline: { cls: "pill pill-low", icon: "◆" },
  unscored: { cls: "pill pill-unscored", icon: "◌" },
};

/** Clinical flag chip: color plus icon, so it never relies on color alone. */
export const FlagChip: React.FC<{ flag: string; className?: string; prefix?: string }> = ({
  flag,
  className = "",
  prefix,
}) => {
  const f = FLAG[flag] || FLAG.unscored;
  return (
    <span className={`${f.cls} ${className}`}>
      <span aria-hidden="true" className="text-[0.8em]">
        {f.icon}
      </span>
      {prefix}
      {flag}
    </span>
  );
};

/** Dot color for a flag, used on chart points. */
export const flagDot = (flag: string): string =>
  flag === "high" || flag === "abnormal"
    ? "#e5243b"
    : flag === "low" || flag === "borderline"
    ? "#e98a00"
    : flag === "normal"
    ? "#1e9e5a"
    : "#9a93ad";

/** Small centrifuge spinner for busy states. */
export const Spinner: React.FC<{ className?: string }> = ({ className = "" }) => (
  <svg viewBox="0 0 20 20" className={`spin w-4 h-4 ${className}`} aria-hidden="true">
    <circle cx="10" cy="10" r="8" fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2" />
    <circle cx="10" cy="3" r="2.2" fill="currentColor" />
    <circle cx="16.1" cy="13.5" r="2.2" fill="currentColor" fillOpacity="0.7" />
    <circle cx="3.9" cy="13.5" r="2.2" fill="currentColor" fillOpacity="0.45" />
  </svg>
);

/** Recharts takes raw colors, not Tailwind classes. */
export const CHART = {
  value: "#5636c9",
  band: "#1e9e5a",
  bound: "#0f6239",
  grid: "rgba(27,21,48,0.08)",
  tick: "#4a4360",
};
