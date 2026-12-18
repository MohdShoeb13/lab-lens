import React, { useMemo } from "react";
import { AnimatePresence, motion } from "motion/react";
import type { LongitudinalSnapshot } from "../types";
import { CAP_CYCLE } from "../ui";

interface Props {
  snapshot: LongitudinalSnapshot | null;
  compact: boolean;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const prettyDate = (iso: string) => {
  const [y, m] = iso.split("-");
  const mi = Number(m) - 1;
  return mi >= 0 && mi < 12 ? `${MONTHS[mi]} ${y}` : iso;
};

export interface Sample {
  date: string;
  count: number;
  lab: string;
  restatementOnly: boolean;
  fill: number;
  color: string;
}

/**
 * One sample per collection date. Fill = results recorded on that date, relative to the fullest report.
 * A date seen only in a later report's trend column (never as its own full report) is a restatement.
 * Shared by the 2D rack and the 3D viewer so both always agree.
 */
export const computeSamples = (snapshot: LongitudinalSnapshot | null): Sample[] => {
  if (!snapshot) return [];
  const rows = snapshot.report_dates.map((date) => {
    let count = 0;
    let full = false;
    let lab = "";
    for (const s of snapshot.series) {
      for (const p of s.points) {
        if (p.collection_date !== date) continue;
        count++;
        if (p.source_kind === "full_report") full = true;
        if (!lab) lab = p.lab_name;
      }
    }
    const report = snapshot.reports.find((r) => r.collection_date === date && r.source_kind === "full_report");
    return { date, count, lab: report?.lab_name || lab, restatementOnly: !full };
  });
  const max = Math.max(1, ...rows.map((r) => r.count));
  return rows.map((r, i) => ({ ...r, fill: r.count / max, color: CAP_CYCLE[i % CAP_CYCLE.length] }));
};

export const SampleRack: React.FC<Props> = ({ snapshot, compact }) => {
  const samples: Sample[] = useMemo(() => computeSamples(snapshot), [snapshot]);

  const tubeW = compact ? 34 : 52;
  const tubeH = compact ? 104 : 200;
  const capH = compact ? 12 : 20;
  const empty = samples.length === 0;

  return (
    <div
      className="relative"
      role="img"
      aria-label={empty ? "Sample rack: no reports yet" : `Sample rack: ${samples.length} report dates`}
    >
      <div className="relative flex items-end justify-center gap-3 sm:gap-5 px-5" style={{ minHeight: tubeH + capH }}>
        {/* rack plate, in front of the tubes */}
        <div
          className="absolute left-0 right-0 rounded-[14px] z-10 pointer-events-none"
          style={{
            bottom: tubeH * 0.22,
            height: compact ? 14 : 22,
            background: "linear-gradient(180deg, rgb(255 255 255 / 0.55), rgb(174 214 226 / 0.55)), #619abf",
            boxShadow: "0 10px 22px -8px rgb(53 93 128 / 0.5), inset 0 1px 0 rgb(255 255 255 / 0.8)",
          }}
          aria-hidden="true"
        />

        <div className="relative flex items-end gap-3 sm:gap-5">
        {empty &&
          [0, 1, 2, 3].map((i) => (
            <div key={`ghost-${i}`} className="flex flex-col items-center" aria-hidden="true">
              <div
                className="rounded-[8px_8px_4px_4px] border-2 border-dashed border-steel/30"
                style={{ width: tubeW + 6, height: capH }}
              />
              <div
                className="rounded-[6px_6px_999px_999px] border-2 border-dashed border-steel/30"
                style={{ width: tubeW, height: tubeH }}
              />
            </div>
          ))}

        <AnimatePresence initial={true}>
          {samples.map((s, i) => (
            <motion.div
              key={s.date}
              className="group relative flex flex-col items-center"
              initial={{ y: -70, opacity: 0, rotate: -6 }}
              animate={{ y: 0, opacity: 1, rotate: 0 }}
              exit={{ y: -40, opacity: 0, transition: { duration: 0.2 } }}
              transition={{ type: "spring", stiffness: 260, damping: 18, delay: 0.15 + i * 0.09 }}
              title={`${prettyDate(s.date)} · ${s.lab} · ${s.count} results${s.restatementOnly ? " (trend column only)" : ""}`}
            >
              {/* cap */}
              <div
                className="tube-cap relative z-0"
                style={{
                  width: tubeW + 6,
                  height: s.restatementOnly ? capH * 0.6 : capH,
                  background: s.restatementOnly ? "transparent" : s.color,
                  border: s.restatementOnly ? `2px dashed ${s.color}` : undefined,
                }}
              />
              {/* glass */}
              <div className="tube" style={{ width: tubeW, height: tubeH }}>
                <motion.div
                  className={`absolute left-0 right-0 bottom-0 ${s.restatementOnly ? "tube-hatched" : ""}`}
                  style={{ backgroundColor: s.color, borderRadius: "40% 40% 0 0 / 8px 8px 0 0" }}
                  initial={{ height: "0%" }}
                  animate={{ height: `${Math.max(10, s.fill * 86)}%` }}
                  transition={{ duration: 1.1, ease: [0.22, 1, 0.36, 1], delay: 0.45 + i * 0.09 }}
                />
              </div>
            </motion.div>
          ))}
        </AnimatePresence>
        </div>
      </div>

      {/* labels */}
      <div className="flex justify-center gap-3 sm:gap-5 px-5 mt-3">
        {empty
          ? [0, 1, 2, 3].map((i) => <div key={i} style={{ width: tubeW + 6 }} />)
          : samples.map((s) => (
              <div key={s.date} className="text-center" style={{ width: Math.max(tubeW + 6, compact ? 54 : 70) }}>
                <div className={`font-medium leading-tight ${compact ? "text-[11px]" : "text-[13px]"}`}>
                  {prettyDate(s.date)}
                </div>
                {!compact && (
                  <div className="text-[11px] text-ink-2 leading-tight mt-0.5">
                    {s.restatementOnly ? "Trend column" : `${s.count} results`}
                  </div>
                )}
              </div>
            ))}
      </div>
      {empty && (
        <p className={`text-center text-ink-2 mt-1 ${compact ? "text-[12px]" : "text-[14px]"}`}>
          No samples yet. Load reports to fill the rack.
        </p>
      )}
    </div>
  );
};
