import React, { useState } from "react";
import { Activity, AlertTriangle, Clock, ShieldCheck } from "lucide-react";
import type { TelemetrySummary } from "../types";
import { Spinner } from "../ui";

interface Props {
  telemetry: TelemetrySummary | null;
  offline?: boolean;
}

export const TelemetryTab: React.FC<Props> = ({ telemetry, offline = false }) => {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  if (!telemetry) {
    if (offline) {
      return (
        <div className="note note-high text-[14px]" role="alert">
          Telemetry is unavailable while the LabLens backend is offline. Start the server and refresh to load activity.
        </div>
      );
    }
    return (
      <div className="flex items-center justify-center gap-2 py-12 text-[15px] font-semibold text-ink-2" role="status">
        <Spinner /> Loading telemetry…
      </div>
    );
  }

  const stats: Array<{ label: string; icon?: React.ReactNode; value: React.ReactNode; tone: string }> = [
    { label: "Events logged", icon: <Activity className="w-4 h-4" />, value: telemetry.total_events, tone: "text-ink" },
    {
      label: "Average response",
      icon: <Clock className="w-4 h-4" />,
      value: (
        <>
          {telemetry.avg_latency_ms}
          <span className="text-[18px] tracking-normal ml-1 text-ink-2 font-bold">ms</span>
        </>
      ),
      tone: "text-ink",
    },
    { label: "Tokens sent", value: telemetry.total_prompt_tokens, tone: "text-ink" },
    { label: "Tokens received", value: telemetry.total_completion_tokens, tone: "text-ink" },
    {
      label: "Personal details removed",
      icon: <ShieldCheck className="w-4 h-4" />,
      value: telemetry.total_pii_redactions,
      tone: "text-ok",
    },
    {
      label: "Rejected / review / citation",
      icon: <AlertTriangle className="w-4 h-4" />,
      value: `${telemetry.failed_ingests} / ${telemetry.review_flags_count ?? telemetry.verification_warnings_count} / ${telemetry.citation_warnings_count ?? 0}`,
      tone: "text-high",
    },
  ];

  return (
    <div className="space-y-5">
      <div className="sheet grid grid-cols-2 lg:grid-cols-6 overflow-hidden">
        {stats.map((s, i) => (
          <div
            key={s.label}
            className={`p-5 border-line ${i % 2 === 1 ? "border-l" : ""} ${i > 0 ? "lg:border-l" : ""} ${
              i >= 2 ? "border-t lg:border-t-0" : ""
            }`}
          >
            <div className="h-sub flex items-center gap-1.5">
              {s.icon && <span className="text-[var(--cap-deep)]">{s.icon}</span>}
              {s.label}
            </div>
            <div className={`readout text-[42px] mt-2.5 ${s.tone}`}>
              {s.value}
            </div>
          </div>
        ))}
      </div>

      <div className="sheet overflow-hidden">
        <div className="p-6 flex flex-wrap items-end justify-between gap-3">
          <h3 className="h-section">Recent activity</h3>
          <p className="text-[14px] text-ink-2 max-w-[65ch]">
            Only counts, timings, token use, warnings and error codes are stored. Never patient names, dates of birth
            or filenames. Records stay in local SQLite on this machine, and raw extracted report text is cleared as
            soon as a staged import is saved.
          </p>
        </div>
        <div className="overflow-x-auto scroll-thin">
          <table className="data-table">
            <thead>
              <tr>
                <th className="!pl-6">Time (UTC)</th>
                <th>Event</th>
                <th>Status</th>
                <th>Provider and model</th>
                <th>Took</th>
                <th>Tokens in / out</th>
                <th>Details removed</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {telemetry.recent_events.length === 0 ? (
                <tr>
                  <td colSpan={8} className="!py-10 text-center text-ink-2 text-[14px]">
                    Nothing logged yet. Load a sample report to see activity here.
                  </td>
                </tr>
              ) : (
                telemetry.recent_events.map((ev) => {
                  const detailStr = JSON.stringify(ev.detail);
                  const isExpanded = !!expandedIds[ev.event_id];
                  return (
                    <tr key={ev.event_id} className="hover:bg-[var(--tint)]">
                      <td className="!pl-6 text-[12.5px] text-ink-2 whitespace-nowrap">
                        {ev.timestamp.replace("T", " ").slice(0, 19)} UTC
                      </td>
                      <td className="font-bold whitespace-nowrap">
                        {ev.event_type === "qa"
                          ? "Q&A"
                          : ev.event_type.charAt(0).toUpperCase() + ev.event_type.slice(1)}
                      </td>
                      <td>
                        <span
                          className={
                            ev.status === "ok"
                              ? "pill pill-normal"
                              : ev.status === "refused"
                              ? "pill pill-low"
                              : "pill pill-high"
                          }
                        >
                          {ev.status}
                        </span>
                      </td>
                      <td className="text-[12.5px] text-ink-2">
                        {ev.provider}/{ev.model}
                      </td>
                      <td className="font-semibold whitespace-nowrap">{ev.latency_ms} ms</td>
                      <td className="whitespace-nowrap">
                        {ev.prompt_tokens} / {ev.completion_tokens}
                      </td>
                      <td className="font-bold text-ok">{ev.pii_redactions}</td>
                      <td className="font-mono text-[12px] text-ink-2 max-w-xs">
                        <div className={isExpanded ? "break-all whitespace-pre-wrap" : "truncate"}>
                          {detailStr}
                        </div>
                        {detailStr.length > 48 && (
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedIds((prev) => ({ ...prev, [ev.event_id]: !prev[ev.event_id] }))
                            }
                            className="text-[11.5px] font-sans font-medium text-[var(--cap-deep)] underline mt-0.5 cursor-pointer"
                            aria-expanded={isExpanded}
                          >
                            {isExpanded ? "Hide detail" : "Show detail"}
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
