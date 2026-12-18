import React, { useMemo, useState } from "react";
import {
  Activity,
  AlertCircle,
  GitBranch,
  Info,
  Layers,
  Search,
  ShieldAlert,
} from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { motion } from "motion/react";
import type { AssaySeries, LongitudinalSnapshot } from "../types";
import { CHART, FlagChip, flagDot } from "../ui";

interface Props {
  snapshot: LongitudinalSnapshot | null;
  onGoIngest: () => void;
}

export const TrendsTab: React.FC<Props> = ({ snapshot, onGoIngest }) => {
  const [query, setQuery] = useState("");
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  const [selectedCode, setSelectedCode] = useState<string | null>(null);

  const filteredSeries = useMemo(() => {
    if (!snapshot) return [];
    return snapshot.series.filter((s) => {
      if (onlyFlagged && !s.persistent_out_of_range && !s.has_interval_drift && s.latest_flag === "normal") {
        return false;
      }
      if (!query.trim()) return true;
      const q = query.toLowerCase();
      return (
        s.display_name.toLowerCase().includes(q) ||
        s.category.toLowerCase().includes(q) ||
        s.canonical_code.toLowerCase().includes(q)
      );
    });
  }, [snapshot, query, onlyFlagged]);

  const activeSeries: AssaySeries | null = useMemo(() => {
    if (!snapshot || snapshot.series.length === 0) return null;
    if (selectedCode) {
      const found = snapshot.series.find((s) => s.canonical_code === selectedCode);
      if (found) return found;
    }
    return (
      snapshot.series.find((s) => s.has_interval_drift) ||
      snapshot.series.find((s) => s.persistent_out_of_range) ||
      snapshot.series[0]
    );
  }, [snapshot, selectedCode]);

  if (!snapshot || snapshot.series.length === 0) {
    return (
      <div className="sheet px-6 py-16 text-center flex flex-col items-center">
        <span className="w-14 h-14 rounded-full bg-[var(--cap)] flex items-center justify-center mb-5">
          <Activity className="w-6 h-6 text-ink" />
        </span>
        <h2 className="h-section">Nothing to chart yet</h2>
        <p className="text-[15px] text-ink-2 mt-2 max-w-[46ch]">
          Load the sample reports or upload your own PDF on the Ingest tab, and your trends will appear here.
        </p>
        <button onClick={onGoIngest} className="btn btn-ink mt-6">
          Go to Ingest
        </button>
      </div>
    );
  }

  const flipsPrevented = snapshot.interval_drift_events.filter((e) => e.retroactive_flip_prevented).length;
  const chartData =
    activeSeries?.points
      .filter((p) => p.canonical_value !== null)
      .map((p) => ({
        date: p.collection_date,
        ts: Date.parse(`${p.collection_date}T00:00:00Z`),
        value: p.canonical_value,
        refLow: p.canonical_ref_low,
        refHigh: p.canonical_ref_high,
        raw: `${p.raw_value} ${p.raw_unit}`,
        interval: p.raw_ref_interval || "Not Printed",
        flag: p.flag_status,
        censored: /^\s*[<>≤≥]/.test(p.raw_value),
      })) || [];

  const formatChartDate = (ts: number) => {
    const d = new Date(ts);
    return Number.isNaN(d.getTime()) ? String(ts) : d.toISOString().slice(0, 10);
  };

  const renderStatusMarker = (p: {
    cx?: number;
    cy?: number;
    index?: number;
    payload?: { flag: string; censored?: boolean };
  }) => {
    if (p.cx == null || p.cy == null) return <g key={`empty-${p.index}`} />;
    const flag = p.payload?.flag ?? "unscored";
    const censored = !!p.payload?.censored;
    const color = flagDot(flag);
    const fill = censored || flag === "unscored" ? "#ffffff" : color;
    const stroke = censored || flag === "unscored" ? color : "#ffffff";
    const sw = 2.2;

    if (flag === "high" || flag === "abnormal") {
      // Upward triangle ▲
      return (
        <polygon
          key={`dot-${p.index}`}
          points={`${p.cx},${p.cy - 7.5} ${p.cx - 7},${p.cy + 6} ${p.cx + 7},${p.cy + 6}`}
          fill={fill}
          stroke={stroke}
          strokeWidth={sw}
        />
      );
    }
    if (flag === "low") {
      // Downward triangle ▼
      return (
        <polygon
          key={`dot-${p.index}`}
          points={`${p.cx},${p.cy + 7.5} ${p.cx - 7},${p.cy - 6} ${p.cx + 7},${p.cy - 6}`}
          fill={fill}
          stroke={stroke}
          strokeWidth={sw}
        />
      );
    }
    if (flag === "borderline") {
      // Diamond ◆
      return (
        <polygon
          key={`dot-${p.index}`}
          points={`${p.cx},${p.cy - 7.5} ${p.cx + 7.5},${p.cy} ${p.cx},${p.cy + 7.5} ${p.cx - 7.5},${p.cy}`}
          fill={fill}
          stroke={stroke}
          strokeWidth={sw}
        />
      );
    }
    // Circle ● (or hollow circle ◌ for unscored / censored)
    return (
      <circle
        key={`dot-${p.index}`}
        cx={p.cx}
        cy={p.cy}
        r={6.5}
        fill={fill}
        stroke={stroke}
        strokeWidth={sw}
        strokeDasharray={flag === "unscored" ? "3 2" : undefined}
      />
    );
  };


  // Shade the reference range only where the report printed both bounds. Never invent a bound.
  const bandData = chartData.map((d) => ({
    ...d,
    band: d.refLow !== null && d.refHigh !== null ? [d.refLow, d.refHigh] : null,
  }));
  const hasBand = bandData.some((d) => d.band !== null);

  const kpis: Array<{ label: string; value: React.ReactNode; sub: React.ReactNode; tone: string }> = [
    {
      label: "Report dates",
      value: snapshot.report_dates.length,
      sub: `${snapshot.report_dates[0]} to ${snapshot.report_dates[snapshot.report_dates.length - 1]}`,
      tone: "text-ink",
    },
    {
      label: "Persistent out-of-range",
      value: snapshot.persistent_flags.length,
      sub: "Latest 2+ reports in a row",
      tone: "text-high",
    },
    {
      label: "False flags prevented",
      value: flipsPrevented,
      sub: `From ${snapshot.interval_drift_events.length} range changes`,
      tone: "text-[var(--cap-deep)]",
    },
    {
      label: "Similar tests kept apart",
      value: snapshot.assay_splits_preserved.length,
      sub: "Free and total never merged",
      tone: "text-[var(--cap-deep)]",
    },
    {
      label: "Missing from latest",
      value: snapshot.not_measured_in_latest.length,
      sub: "Not tested, not zero",
      tone: "text-ink",
    },
  ];

  return (
    <div className="space-y-5">
      {/* KPI strip */}
      <div className="sheet grid grid-cols-2 lg:grid-cols-5 overflow-hidden">
        {kpis.map((k, i) => (
          <div
            key={k.label}
            className={`p-5 ${i > 0 ? "lg:border-l" : ""} ${i % 2 === 1 ? "border-l" : ""} ${
              i >= 2 ? "border-t lg:border-t-0" : ""
            } ${i === kpis.length - 1 && kpis.length % 2 === 1 ? "col-span-2 lg:col-span-1" : ""} border-line`}
          >
            <div className="h-sub">{k.label}</div>
            <div className={`readout text-[46px] mt-2 ${k.tone}`}>{k.value}</div>
            <div className="text-[12.5px] text-ink-2 mt-2">{k.sub}</div>
          </div>
        ))}
      </div>

      {/* Interval drift audit */}
      {snapshot.interval_drift_events.length > 0 && (
        <div className="sheet p-6">
          <div className="flex items-start gap-3 mb-4">
            <span className="w-9 h-9 rounded-full bg-low-bg flex items-center justify-center shrink-0">
              <ShieldAlert className="w-4.5 h-4.5 text-low" />
            </span>
            <div>
              <h2 className="h-section">Reference ranges that changed</h2>
              <p className="text-[14px] text-ink-2 mt-1">
                Each value is judged by its own report's range, not today's. Select one to see its chart.
              </p>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5">
            {snapshot.interval_drift_events.map((ev, i) => (
              <button
                key={i}
                onClick={() => setSelectedCode(ev.canonical_code)}
                className={`tile text-left p-4 cursor-pointer ${
                  activeSeries?.canonical_code === ev.canonical_code ? "!border-[var(--cap-deep)] !bg-[var(--tint)]" : ""
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[15px] font-bold">{ev.display_name}</span>
                  {ev.retroactive_flip_prevented && <span className="pill pill-low">False flag prevented</span>}
                </div>
                <p className="text-[13px] text-ink-2 mt-1.5 leading-relaxed">{ev.example_detail}</p>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Explorer */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Biomarker list */}
        <div className="sheet lg:col-span-4 overflow-hidden flex flex-col max-h-[760px]">
          <div className="p-5 pb-4 space-y-3 border-b border-line">
            <h2 className="h-section">
              Tests <span className="text-ink-2 font-semibold">{filteredSeries.length}</span>
            </h2>
            <div className="relative">
              <Search className="w-4 h-4 text-ink-2 absolute left-3 top-3" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search, e.g. potassium or T3"
                className="field w-full pl-9 pr-3 py-2.5 text-[14px]"
                aria-label="Search tests"
              />
            </div>
            <label className="flex items-center gap-2 text-[13px] font-semibold cursor-pointer">
              <input
                type="checkbox"
                checked={onlyFlagged}
                onChange={(e) => setOnlyFlagged(e.target.checked)}
                className="w-4 h-4 accent-[var(--cap-deep)]"
              />
              Only flagged tests or changed ranges
            </label>
          </div>

          <div className="overflow-y-auto scroll-thin p-2">
            {filteredSeries.map((s) => {
              const selected = activeSeries?.canonical_code === s.canonical_code;
              const latest = s.points[s.points.length - 1];
              return (
                <button
                  key={s.canonical_code}
                  onClick={() => setSelectedCode(s.canonical_code)}
                  aria-current={selected ? "true" : undefined}
                  className={`relative w-full text-left px-4 py-3 rounded-2xl transition-colors cursor-pointer ${
                    selected ? "bg-[var(--tint)]" : "hover:bg-[var(--tint)]/60"
                  }`}
                >
                  {selected && (
                    <motion.span
                      layoutId="test-marker"
                      className="absolute left-0 top-3 bottom-3 w-1.5 rounded-full bg-[var(--cap)]"
                    />
                  )}
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[15px] font-bold truncate">{s.display_name}</span>
                    <FlagChip flag={s.latest_flag} />
                  </div>
                  <div className="flex items-center justify-between mt-1 text-[12.5px] text-ink-2">
                    <span>
                      {s.category}, {s.measured_count} {s.measured_count === 1 ? "result" : "results"}
                    </span>
                    <span className="font-semibold text-ink whitespace-nowrap">
                      {latest.raw_value} {latest.raw_unit}
                    </span>
                  </div>
                  {(s.persistent_out_of_range ||
                    s.has_interval_drift ||
                    s.anti_collision_group ||
                    s.not_measured_in_latest) && (
                    <div className="flex flex-wrap gap-1 mt-2">
                      {s.persistent_out_of_range && <span className="pill pill-high">Out of range in latest 2+</span>}
                      {s.has_interval_drift && <span className="pill pill-low">Range changed</span>}
                      {s.anti_collision_group && <span className="pill pill-quiet">Kept separate</span>}
                      {s.not_measured_in_latest && <span className="pill pill-unscored">Not in latest</span>}
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {/* Detail */}
        <div className="lg:col-span-8 space-y-5">
          {activeSeries && (
            <div className="sheet p-6">
              <div className="flex flex-wrap items-start justify-between gap-4 mb-5">
                <div>
                  <h3 className="h-display text-[clamp(34px,3.6vw,48px)]">{activeSeries.display_name}</h3>
                  <div className="flex items-center gap-2 flex-wrap mt-3">
                    <span className="pill pill-quiet">{activeSeries.category}</span>
                    {activeSeries.canonical_unit && (
                      <span className="pill pill-quiet">Shown in {activeSeries.canonical_unit}</span>
                    )}
                  </div>
                  {activeSeries.anti_collision_group && (
                    <p className="text-[13px] text-ink-2 mt-2.5 flex items-center gap-1.5">
                      <GitBranch className="w-4 h-4 text-[var(--cap-deep)]" /> Kept apart from similar tests in group{" "}
                      <code>{activeSeries.anti_collision_group}</code>, never merged.
                    </p>
                  )}
                </div>
                <div className="text-right">
                  <div className="h-sub mb-1.5">Latest result</div>
                  <FlagChip flag={activeSeries.latest_flag} className="!text-[14px] !px-3 !py-1" />
                </div>
              </div>

              {chartData.length > 0 ? (
                <div className="w-full mb-6">
                  <div
                    className="h-72 w-full"
                    role="img"
                    aria-label={`Trend chart for ${activeSeries.display_name} (${activeSeries.canonical_unit}) across ${chartData.length} measurements. Full values and report ranges are listed in the table below.`}
                  >
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={bandData} margin={{ top: 12, right: 20, left: 8, bottom: 4 }}>
                        <defs>
                          {/* Hatched band for the range printed on each report */}
                          <pattern
                            id="range-hatch"
                            width="7"
                            height="7"
                            patternUnits="userSpaceOnUse"
                            patternTransform="rotate(45)"
                          >
                            <rect width="7" height="7" fill="#aed6e2" fillOpacity="0.3" />
                            <line x1="0" y1="0" x2="0" y2="7" stroke={CHART.band} strokeOpacity="0.45" strokeWidth="2" />
                          </pattern>
                        </defs>
                        <CartesianGrid stroke={CHART.grid} vertical={false} strokeDasharray="2 6" />
                        <XAxis
                          dataKey="ts"
                          type="number"
                          scale="time"
                          domain={["dataMin", "dataMax"]}
                          padding={{ left: 24, right: 24 }}
                          tickFormatter={formatChartDate}
                          tick={{ fontSize: 12, fill: CHART.tick, fontWeight: 500 }}
                          axisLine={{ stroke: CHART.grid }}
                          tickLine={false}
                          tickMargin={8}
                        />
                        <YAxis
                          tick={{ fontSize: 12, fill: CHART.tick }}
                          domain={["auto", "auto"]}
                          axisLine={false}
                          tickLine={false}
                          label={
                            activeSeries.canonical_unit
                              ? {
                                  value: activeSeries.canonical_unit,
                                  angle: -90,
                                  position: "insideLeft",
                                  style: { fill: CHART.tick, fontSize: 12, textAnchor: "middle" },
                                }
                              : undefined
                          }
                        />
                        <Tooltip
                          labelFormatter={(label) => formatChartDate(Number(label))}
                          formatter={(val, name, item) => {
                            if (Array.isArray(val)) {
                              return [`${val[0]} – ${val[1]}`, name];
                            }
                            if (name === `Value (${activeSeries.canonical_unit})` && item?.payload?.censored) {
                              return [`${item.payload.raw} (censored limit)`, name];
                            }
                            return [val, name];
                          }}
                          contentStyle={{
                            fontSize: "13px",
                            borderRadius: "14px",
                            border: "1px solid rgba(56,56,66,0.1)",
                            boxShadow: "0 10px 24px -12px rgba(53,93,128,0.35)",
                            fontFamily: "inherit",
                          }}
                          labelStyle={{ fontWeight: 600, color: "#383842" }}
                        />
                        {hasBand && (
                          <Area
                            type="stepAfter"
                            dataKey="band"
                            name="Report reference range"
                            stroke="none"
                            fill="url(#range-hatch)"
                            fillOpacity={1}
                            connectNulls={false}
                            activeDot={false}
                          />
                        )}
                        <Line
                          type="stepAfter"
                          dataKey="refHigh"
                          name="Report ref max"
                          stroke={CHART.bound}
                          strokeOpacity={0.5}
                          strokeDasharray="5 5"
                          dot={{ r: 2.5 }}
                          connectNulls
                        />
                        <Line
                          type="stepAfter"
                          dataKey="refLow"
                          name="Report ref min"
                          stroke={CHART.bound}
                          strokeOpacity={0.5}
                          strokeDasharray="5 5"
                          dot={{ r: 2.5 }}
                          connectNulls
                        />
                        <Line
                          type="linear"
                          dataKey="value"
                          name={`Value (${activeSeries.canonical_unit})`}
                          stroke={CHART.value}
                          strokeWidth={2.5}
                          animationDuration={900}
                          dot={renderStatusMarker}
                          activeDot={{ r: 8, stroke: "#fff", strokeWidth: 3, fill: CHART.value }}
                        />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="mt-3 flex flex-wrap items-center justify-center gap-x-5 gap-y-1.5 text-[12.5px] text-ink-2">
                    <span className="flex items-center gap-1.5">
                      <span className="w-5 h-[3px] rounded-full" style={{ background: CHART.value }} /> Your value
                    </span>
                    {hasBand ? (
                      <span className="flex items-center gap-1.5">
                        <span
                          className="w-5 h-3 rounded-[4px]"
                          style={{
                            background:
                              "repeating-linear-gradient(-45deg, rgb(97 154 191 / 0.5) 0 2px, rgb(174 214 226 / 0.35) 2px 5px)",
                          }}
                        />{" "}
                        Range printed on each report
                      </span>
                    ) : (
                      <span className="flex items-center gap-1.5">
                        <span className="w-5 border-t-2 border-dashed" style={{ borderColor: CHART.bound }} /> Report's
                        limit (one-sided, so no band)
                      </span>
                    )}
                    <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="inline-flex items-center gap-1">
                        <span className="text-ok" aria-hidden="true">●</span> normal
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <span className="text-high" aria-hidden="true">▲</span> high / abnormal
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <span className="text-low" aria-hidden="true">▼</span> low
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <span className="text-low" aria-hidden="true">◆</span> borderline
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <span className="text-ink-2" aria-hidden="true">◌</span> unscored / limit
                      </span>
                    </span>
                  </div>
                  <p className="text-[12.5px] text-ink-2 text-center mt-1.5">
                    The band steps when a lab revises its range. Each point is judged only by its own report.
                  </p>
                </div>
              ) : (
                <div className="note note-cap text-[14px] text-ink-2 mb-5">
                  This test reports words, not numbers, so it is shown as a table only.
                </div>
              )}

              <div className="overflow-x-auto scroll-thin rounded-2xl border border-line">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Date and source</th>
                      <th>Reported</th>
                      <th>Converted</th>
                      <th>Report's range</th>
                      <th>Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeSeries.points.map((pt) => (
                      <tr key={`${pt.report_id}-${pt.collection_date}`}>
                        <td>
                          <div className="font-bold">{pt.collection_date}</div>
                          <div className="text-[12px] text-ink-2 mt-0.5">{pt.lab_name}</div>
                          <span
                            className={`mt-1.5 ${pt.source_kind === "full_report" ? "pill pill-quiet" : "pill pill-unscored"}`}
                          >
                            {pt.source_kind === "full_report" ? "Full report" : "Trend column"}
                          </span>
                        </td>
                        <td className="font-semibold whitespace-nowrap">
                          {pt.raw_value} {pt.raw_unit}
                        </td>
                        <td className="whitespace-nowrap">
                          {pt.canonical_value !== null ? (
                            <>
                              {pt.canonical_value} {pt.canonical_unit}
                              {pt.unit_converted && <span className="block text-[12px] text-ink-2">converted</span>}
                            </>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="whitespace-nowrap">
                          {pt.raw_ref_interval || <span className="italic text-ink-2">Not printed</span>}
                        </td>
                        <td>
                          <FlagChip flag={pt.flag_status} />
                          <p className="text-[12.5px] text-ink-2 mt-1">{pt.flag_reason}</p>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div className="sheet p-6">
              <h4 className="h-section !text-[20px] flex items-center gap-2">
                <Layers className="w-5 h-5 text-[var(--cap-deep)]" /> Similar tests kept apart
              </h4>
              {snapshot.assay_splits_preserved.length === 0 ? (
                <p className="text-[14px] text-ink-2 mt-3">No look-alike tests loaded yet.</p>
              ) : (
                <ul className="space-y-2 mt-4">
                  {snapshot.assay_splits_preserved.map((sp) => (
                    <li key={sp.group} className="rounded-2xl bg-[var(--tint)] p-3.5">
                      <div className="font-bold text-[15px]">{sp.separate_series.join(" ≠ ")}</div>
                      <p className="text-[13px] text-ink-2 mt-0.5">{sp.reason}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="sheet p-6">
              <h4 className="h-section !text-[20px] flex items-center gap-2">
                <Info className="w-5 h-5 text-[var(--cap-deep)]" /> Not in the {snapshot.report_dates[snapshot.report_dates.length - 1]} report
              </h4>
              {snapshot.not_measured_in_latest.length === 0 ? (
                <p className="text-[14px] text-ink-2 mt-3">Every test you track appears in the latest report.</p>
              ) : (
                <ul className="mt-3 max-h-48 overflow-y-auto scroll-thin">
                  {snapshot.not_measured_in_latest.map((nm) => (
                    <li
                      key={nm.canonical_code}
                      className="flex items-center justify-between gap-3 border-b border-line last:border-b-0 py-2.5 text-[14px]"
                    >
                      <span className="font-semibold">{nm.display_name}</span>
                      <span className="text-[12.5px] text-ink-2 text-right">
                        last {nm.last_measured_date}, {nm.last_value} {nm.last_unit}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {snapshot.unscored_observations.length > 0 && (
            <div className="note note-cap text-[14px] flex items-start gap-2.5">
              <AlertCircle className="w-5 h-5 text-[var(--cap-deep)] shrink-0 mt-0.5" />
              <div className="space-y-1">
                <strong>Unscored observations ({snapshot.unscored_observations.length}):</strong>
                <ul className="list-disc pl-5 space-y-0.5 text-[13.5px]">
                  {snapshot.unscored_observations.map((u, idx) => (
                    <li key={`${u.canonical_code}-${u.collection_date}-${idx}`}>
                      <strong>{u.display_name}</strong> on {u.collection_date} ({u.raw_value} {u.raw_unit}): {u.reason}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
