/** Shared pieces of the "clinical glass" design system (see index.css). */
import React, { useMemo } from "react";
import {
  motion,
  useMotionTemplate,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from "motion/react";

/** Liquid colors cycled across the sample rack: sky to steel. */
export const CAP_CYCLE = ["#aed6e2", "#8cc2d9", "#619abf", "#4f83ab"];

const FLAG: Record<string, { cls: string; icon: string }> = {
  normal: { cls: "pill pill-normal", icon: "●" },
  high: { cls: "pill pill-high", icon: "▲" },
  abnormal: { cls: "pill pill-abnormal", icon: "✦" },
  low: { cls: "pill pill-low", icon: "▼" },
  borderline: { cls: "pill pill-borderline", icon: "◆" },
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
  flag === "high"
    ? "#b44a49"
    : flag === "abnormal"
    ? "#7c306b"
    : flag === "low"
    ? "#c86a1f"
    : flag === "borderline"
    ? "#946d0c"
    : flag === "normal"
    ? "#3aa66a"
    : "#646b75";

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
  value: "#355d80",
  band: "#619abf",
  bound: "#47739a",
  grid: "rgba(56,56,66,0.08)",
  tick: "#565b66",
};

/** Display rounding for converted values: whole numbers from 100, one decimal from 10, else two. */
export const fmtNum = (v: number): string => {
  const a = Math.abs(v);
  const d = a >= 100 ? 0 : a >= 10 ? 1 : 2;
  return String(Number(v.toFixed(d)));
};

/**
 * Range bar for one result, drawn on the report's own reference range.
 * The track runs a quarter-range past each limit; the marker is clamped to the track.
 * Status comes from the stored flag, never from where the marker sits.
 */
export const RangeBar: React.FC<{ value: number; low: number; high: number; className?: string }> = ({
  value,
  low,
  high,
  className = "",
}) => {
  const span = Math.max(high - low, 1e-9);
  const min = low - span * 0.25;
  const max = high + span * 0.25;
  const pct = (v: number) => ((v - min) / (max - min)) * 100;
  const rawPct = pct(value);
  const clampedLow = rawPct < 0;
  const clampedHigh = rawPct > 100;
  const mark = Math.min(98.5, Math.max(1.5, rawPct));
  return (
    <div className={className}>
      <div className="range-track" aria-hidden="true">
        <div className="range-fill" style={{ left: `${pct(low)}%`, right: `${100 - pct(high)}%` }} />
        <div className="range-mark" style={{ left: `${mark}%` }} />
      </div>
      <div className="relative h-4 mt-1.5 text-[11.5px] text-ink-2" aria-hidden="true">
        <span className="absolute -translate-x-1/2" style={{ left: `${pct(low)}%` }}>
          {fmtNum(low)}
        </span>
        <span className="absolute -translate-x-1/2" style={{ left: `${pct(high)}%` }}>
          {fmtNum(high)}
        </span>
      </div>
      {(clampedLow || clampedHigh) && (
        <div
          className={`text-[11.5px] font-semibold mt-0.5 ${
            clampedHigh ? "text-right text-high" : "text-left text-low"
          }`}
        >
          {clampedLow ? "‹ below scale" : "above scale ›"}
        </div>
      )}
    </div>
  );
};

/**
 * Card that tilts toward the pointer in 3D, with a soft glare that follows it.
 * Plain card on touch screens and under reduced motion.
 */
export const Tilt: React.FC<{ className?: string; children: React.ReactNode; max?: number }> = ({
  className = "",
  children,
  max = 6,
}) => {
  const reduced = useReducedMotion();
  const finePointer = useMemo(() => window.matchMedia("(hover: hover) and (pointer: fine)").matches, []);
  const px = useMotionValue(0.5);
  const py = useMotionValue(0.5);
  const sx = useSpring(px, { stiffness: 170, damping: 18 });
  const sy = useSpring(py, { stiffness: 170, damping: 18 });
  const rotateY = useTransform(sx, [0, 1], [-max, max]);
  const rotateX = useTransform(sy, [0, 1], [max, -max]);
  const gx = useTransform(sx, (v) => `${v * 100}%`);
  const gy = useTransform(sy, (v) => `${v * 100}%`);
  const glare = useMotionTemplate`radial-gradient(380px circle at ${gx} ${gy}, rgb(255 255 255 / 0.45), transparent 50%)`;
  const glareTarget = useMotionValue(0);
  const glareOpacity = useSpring(glareTarget, { stiffness: 200, damping: 26 });

  if (reduced || !finePointer) return <div className={className}>{children}</div>;

  return (
    <motion.div
      className={`relative ${className}`}
      style={{ rotateX, rotateY, transformPerspective: 900 }}
      onPointerMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        px.set((e.clientX - r.left) / r.width);
        py.set((e.clientY - r.top) / r.height);
        glareTarget.set(1);
      }}
      onPointerLeave={() => {
        px.set(0.5);
        py.set(0.5);
        glareTarget.set(0);
      }}
    >
      {children}
      <motion.div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 rounded-[inherit]"
        style={{ background: glare, opacity: glareOpacity }}
      />
    </motion.div>
  );
};

/**
 * Tick gauge (after a monitor dial): `value` of `total` ticks lit in one blue, sweeping 240 degrees.
 * A count, not a grade: callers label it with what was counted.
 */
export const TickGauge: React.FC<{ value: number; total: number; ticks?: number; children?: React.ReactNode }> = ({
  value,
  total,
  ticks = 54,
  children,
}) => {
  const reduced = useReducedMotion();
  const lit = total > 0 ? Math.round((value / total) * ticks) : 0;
  const cx = 150;
  const cy = 150;
  const inner = 104;
  const outer = 134;
  const sky = [174, 214, 226];
  const steel = [53, 93, 128];
  const mix = (k: number) => `rgb(${sky.map((c, j) => Math.round(c + (steel[j] - c) * k)).join(" ")})`;
  return (
    <div className="relative">
      <svg viewBox="0 0 300 236" className="w-full" aria-hidden="true">
        {Array.from({ length: ticks }, (_, i) => {
          const deg = 210 - (i * 240) / (ticks - 1);
          const a = (deg * Math.PI) / 180;
          const on = i < lit;
          return (
            <motion.line
              key={i}
              x1={cx + inner * Math.cos(a)}
              y1={cy - inner * Math.sin(a)}
              x2={cx + outer * Math.cos(a)}
              y2={cy - outer * Math.sin(a)}
              stroke={on ? mix(lit > 1 ? i / (lit - 1) : 1) : "#dde4e7"}
              strokeWidth={5.5}
              strokeLinecap="round"
              initial={reduced ? false : { opacity: 0, pathLength: 0 }}
              animate={{ opacity: 1, pathLength: 1 }}
              transition={{ delay: reduced ? 0 : 0.2 + i * 0.012, duration: 0.25 }}
            />
          );
        })}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center pt-4">{children}</div>
    </div>
  );
};
