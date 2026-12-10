import React, { Suspense, useCallback, useEffect, useState } from "react";
import { Activity, ArrowUpRight, FileUp, FlaskConical, RotateCcw, Stethoscope, TrendingUp } from "lucide-react";
import { AnimatePresence, MotionConfig, motion, preloadFeatures } from "motion/react";
import { api } from "./api";
import { IngestTab } from "./components/IngestTab";
import { QATab } from "./components/QATab";
import { SampleRack, prettyDate } from "./components/SampleRack";
import { TelemetryTab } from "./components/TelemetryTab";
import { TrendsTab } from "./components/TrendsTab";
import type {
  AssaySeries,
  FixtureItem,
  HealthInfo,
  LongitudinalSnapshot,
  RegistryAssay,
  TelemetrySummary,
} from "./types";
import { FlagChip, RangeBar, TickGauge, Tilt, flagDot, fmtNum } from "./ui";

// The 3D viewer (and three.js with it) loads only when the overview first shows.
const SampleViewer3D = React.lazy(() => import("./components/SampleViewer3D"));

const WEBGL_OK = (() => {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
})();

/** If the 3D viewer throws (lost or refused WebGL context), show the flat rack instead of a blank page. */
class ViewerBoundary extends React.Component<{ fallback: React.ReactNode; children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

type TabId = "ingest" | "trends" | "qa" | "telemetry";

const HERO: Record<TabId, { title: string; lead: string }> = {
  ingest: {
    title: "Every result, read against its own report.",
    lead: "LabLens reads your lab PDFs, removes personal details, checks every number against the page, and keeps years of results honest.",
  },
  trends: {
    title: "See what really changed, and what only looked like it.",
    lead: "Each value is judged by the reference range printed on its own report, so a lab's new range can't rewrite your past.",
  },
  qa: {
    title: "Walk into the appointment with the right questions.",
    lead: "Answers use only your verified results, show where each number came from, and never diagnose.",
  },
  telemetry: {
    title: "Your data stays here. Every call is on the record.",
    lead: "Speed, token use and privacy scrubbing for each step, logged on this machine with no personal details.",
  },
};

const TubeMark: React.FC = () => (
  <span className="w-9 h-9 rounded-full glow-pill flex items-center justify-center" aria-hidden="true">
    <svg viewBox="0 0 24 24" className="w-5 h-5">
      <rect x="7.5" y="2.5" width="9" height="4" rx="1.4" fill="#355d80" />
      <path d="M8.5 6.5h7v11a3.5 3.5 0 0 1-7 0z" fill="#fff" stroke="#355d80" strokeWidth="1.5" />
      <path d="M9.3 12.5h5.4v5a2.7 2.7 0 0 1-5.4 0z" fill="#619abf" />
    </svg>
  </span>
);

/** Headline that rises in word by word whenever it changes. */
const RisingTitle: React.FC<{ text: string; className: string }> = ({ text, className }) => (
  <h1 className={className} aria-label={text}>
    {text.split(" ").map((w, i) => (
      <React.Fragment key={i}>
        {/* The space sits between word boxes: a trailing space inside an inline-block collapses. */}
        {i > 0 && " "}
        <span className="inline-block overflow-hidden align-bottom pb-[0.14em] -mb-[0.14em]" aria-hidden="true">
          <motion.span
            className="inline-block"
            initial={{ y: "105%" }}
            animate={{ y: 0 }}
            transition={{ type: "tween", duration: 0.42, ease: [0.22, 1, 0.36, 1], delay: i * 0.03 }}
          >
            {w}
          </motion.span>
        </span>
      </React.Fragment>
    ))}
  </h1>
);

/** Latest point of a series by date (points are not assumed to be sorted). */
const latestPoint = (s: AssaySeries) =>
  [...s.points].sort((a, b) => a.collection_date.localeCompare(b.collection_date))[s.points.length - 1];

/**
 * Up to three results to show on their own report's range: numeric, with both limits printed.
 * Results out of range in several reports come first, then any other flagged result, then the rest.
 */
const pickKeyResults = (series: AssaySeries[]) =>
  series
    .filter((s) => s.value_kind === "numeric" && s.points.length > 0)
    .map((s) => ({ s, p: latestPoint(s) }))
    .filter(
      ({ p }) => p.canonical_value != null && p.canonical_ref_low != null && p.canonical_ref_high != null
    )
    // A reported "<10.00" or ">500" has no single value to mark on a bar.
    .filter(({ p }) => !/^\s*[<>]/.test(p.raw_value))
    .sort((a, b) => {
      const rank = (x: AssaySeries) => (x.persistent_out_of_range ? 0 : x.latest_flag !== "normal" ? 1 : 2);
      return rank(a.s) - rank(b.s);
    })
    .slice(0, 3);

export default function App() {
  const [tab, setTab] = useState<TabId>("ingest");
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [fixtures, setFixtures] = useState<FixtureItem[]>([]);
  const [registry, setRegistry] = useState<RegistryAssay[]>([]);
  const [snapshot, setSnapshot] = useState<LongitudinalSnapshot | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetrySummary | null>(null);
  const [backendOffline, setBackendOffline] = useState(false);

  const refreshAll = useCallback(async () => {
    try {
      const [h, f, reg, snap, telem] = await Promise.all([
        api.health(),
        api.fixtures(),
        api.registry(),
        api.longitudinal(),
        api.telemetry(),
      ]);
      setHealth(h);
      setFixtures(f);
      setRegistry(reg);
      setSnapshot(snap);
      setTelemetry(telem);
      setBackendOffline(false);
    } catch {
      setBackendOffline(true);
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const handleReset = async () => {
    await api.reset();
    await refreshAll();
  };

  // Fetch Motion's layout code up front so the first tab switch animates.
  useEffect(() => {
    preloadFeatures();
  }, []);

  const tabs: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
    { id: "ingest", label: "Ingest & review", icon: <FileUp className="w-4 h-4" /> },
    { id: "trends", label: "Trends", icon: <TrendingUp className="w-4 h-4" /> },
    { id: "qa", label: "Doctor prep", icon: <Stethoscope className="w-4 h-4" /> },
    { id: "telemetry", label: "System health", icon: <Activity className="w-4 h-4" /> },
  ];

  const overview = tab === "ingest";
  const hero = HERO[tab];

  // Real results for the overview cards.
  const persistent = snapshot?.persistent_flags[0];
  const flips = snapshot?.interval_drift_events.filter((e) => e.retroactive_flip_prevented).length ?? 0;
  const hasData = !!snapshot && snapshot.series.length > 0;
  const keyResults = snapshot ? pickKeyResults(snapshot.series) : [];
  // Gauge: latest result of each scored numeric test; unscored and qualitative tests are left out.
  const scored = snapshot?.series.filter((s) => s.value_kind === "numeric" && s.latest_flag !== "unscored") ?? [];
  const inRange = scored.filter((s) => s.latest_flag === "normal").length;
  const testsTracked = snapshot?.series.length ?? 0;
  const dates = snapshot?.report_dates ?? [];

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen p-2.5 sm:p-5 lg:p-7">
        <div className="frame max-w-[1400px] mx-auto min-h-[calc(100vh-56px)] flex flex-col">
          {/* Top bar */}
          <header className="px-4 sm:px-6 pt-4 pb-3 flex flex-wrap items-center gap-x-4 gap-y-3">
            <div className="flex items-center gap-2.5 mr-auto">
              <TubeMark />
              <span className="text-[19px] font-medium tracking-[-0.02em]">LabLens</span>
            </div>

            <nav
              aria-label="Sections"
              className="order-last lg:order-none w-full lg:w-auto flex gap-1.5 overflow-x-auto [scrollbar-width:none] p-0.5"
            >
              {tabs.map((t) => {
                const active = tab === t.id;
                return (
                  <button
                    key={t.id}
                    onClick={() => setTab(t.id)}
                    aria-current={active ? "page" : undefined}
                    className={`relative shrink-0 px-4 py-2 rounded-full text-[14px] cursor-pointer transition-colors ${
                      active ? "" : "bg-white/70 border border-line hover:bg-white"
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="nav-pill"
                        className="absolute inset-0 rounded-full glow-pill"
                        transition={{ type: "spring", stiffness: 420, damping: 34 }}
                      />
                    )}
                    <span className={`relative flex items-center gap-2 ${active ? "text-ink font-medium" : "text-ink-2"}`}>
                      {t.icon}
                      {t.label}
                    </span>
                  </button>
                );
              })}
            </nav>

            <div className="flex items-center gap-2">
              <span
                className="hidden sm:inline-flex items-center gap-2 text-[13px] text-ink-2 px-3 py-2 rounded-full bg-white/70 border border-line"
                title={health ? `${health.provider}/${health.model}` : undefined}
              >
                <span className={`w-2 h-2 rounded-full ${backendOffline ? "bg-high-dot" : "bg-ok-dot"}`} />
                {backendOffline ? "Offline" : health ? `${health.observations_count} results stored` : "Connecting"}
              </span>
              <button onClick={handleReset} title="Reset local SQLite database" className="btn btn-ghost btn-sm">
                <RotateCcw className="w-3.5 h-3.5" /> Reset
              </button>
            </div>
          </header>

          {/* Overview row on Ingest, page title elsewhere */}
          <AnimatePresence mode="wait" initial={true}>
            <motion.section
              key={tab}
              className="px-3 sm:px-6 pt-2 pb-5"
              exit={{ opacity: 0, y: -8, transition: { duration: 0.15 } }}
            >
              {overview ? (
                <div className="grid gap-4 lg:gap-5 xl:grid-cols-[1fr_1.1fr]">
                  {/* Sample rack panel */}
                  <div className="sheet p-6 sm:p-8 flex flex-col">
                    <RisingTitle text={hero.title} className="h-display text-[clamp(28px,3vw,40px)] max-w-[18ch]" />
                    <motion.p
                      className="mt-3 text-[15px] text-ink-2 leading-relaxed max-w-[50ch]"
                      initial={{ opacity: 0, y: 8 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ type: "tween", delay: 0.15, duration: 0.3 }}
                    >
                      {hero.lead}
                    </motion.p>
                    {hasData && (
                      <div className="mt-5">
                        <button onClick={() => setTab("qa")} className="btn btn-cap btn-sm">
                          Prepare for a visit
                        </button>
                      </div>
                    )}
                    <div className="flex-1 mt-6 min-h-[360px] sm:min-h-[400px] flex flex-col">
                      {WEBGL_OK ? (
                        <ViewerBoundary fallback={<SampleRack snapshot={snapshot} compact={false} />}>
                          <Suspense fallback={<SampleRack snapshot={snapshot} compact={false} />}>
                            <SampleViewer3D snapshot={snapshot} />
                          </Suspense>
                        </ViewerBoundary>
                      ) : (
                        <div className="mt-auto">
                          <SampleRack snapshot={snapshot} compact={false} />
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Result cards */}
                  <div className="flex flex-col gap-4 lg:gap-5">
                    {hasData ? (
                      <>
                        <div className="flex flex-wrap items-center gap-3 px-1 pt-1">
                          <span className="w-10 h-10 rounded-full glow-pill flex items-center justify-center" aria-hidden="true">
                            <FlaskConical className="w-[18px] h-[18px] text-steel-deep" />
                          </span>
                          <div className="mr-auto">
                            <h2 className="text-[20px] font-medium tracking-[-0.01em]">Your record</h2>
                            <p className="text-[12.5px] text-ink-2">
                              {dates.length} report dates, {prettyDate(dates[0])} to {prettyDate(dates[dates.length - 1])}
                            </p>
                          </div>
                          <span className="pill pill-cap">{testsTracked} tests tracked</span>
                        </div>

                        <div className={`grid gap-4 lg:gap-5 ${persistent ? "sm:grid-cols-[1.3fr_1fr]" : ""}`}>
                          {persistent && (
                            <Tilt className="sheet p-5">
                              <div className="flex items-start justify-between gap-3">
                                <div>
                                  <div className="text-[15px] font-medium">{persistent.display_name}</div>
                                  <div className="text-[12.5px] text-ink-2 mt-0.5">
                                    Out of range in {persistent.out_of_range_count} of {persistent.measured_count}{" "}
                                    reports
                                  </div>
                                </div>
                                <FlagChip flag={persistent.latest_flag} />
                              </div>
                              <div className="mt-5 grid grid-cols-[auto_auto_1fr] items-end gap-4">
                                <div>
                                  <div className="flex items-center gap-1.5 text-[12.5px] text-ink-2">
                                    <span
                                      className="w-2 h-2 rounded-full"
                                      style={{ background: flagDot(persistent.latest_flag) }}
                                    />
                                    Latest result
                                  </div>
                                  <div className="readout text-[38px] mt-1.5">
                                    {persistent.latest_value}
                                    <span className="text-[13px] text-ink-2 ml-1 tracking-normal">
                                      {persistent.latest_unit}
                                    </span>
                                  </div>
                                </div>
                                <div className="w-px h-14 bg-line rotate-[18deg] mx-1" aria-hidden="true" />
                                <div>
                                  <div className="flex items-center gap-1.5 text-[12.5px] text-ink-2">
                                    <span className="w-2 h-2 rounded-full bg-ok-dot" />
                                    Range on that report
                                  </div>
                                  <div className="readout text-[26px] mt-1.5 pb-1 whitespace-nowrap">{persistent.latest_interval}</div>
                                </div>
                              </div>
                              <div className="text-[12px] text-ink-2 mt-3">Measured {persistent.latest_date}</div>
                            </Tilt>
                          )}

                          <Tilt className="feature p-5 flex flex-col" max={8}>
                            {flips > 0 ? (
                              <>
                                <div className="readout text-[44px]">{flips}</div>
                                <div className="text-[15px] font-medium mt-1">false flags prevented</div>
                                <p className="text-[13px] leading-snug mt-2">
                                  Labs changed their ranges. Each result stayed on the range printed on its own report.
                                </p>
                              </>
                            ) : (
                              <>
                                <div className="readout text-[44px]">{snapshot?.report_dates.length ?? 0}</div>
                                <div className="text-[15px] font-medium mt-1">report dates on record</div>
                                <p className="text-[13px] leading-snug mt-2">
                                  Each result is judged on the range printed on its own report.
                                </p>
                              </>
                            )}
                            <div className="mt-auto pt-4">
                              <button onClick={() => setTab("trends")} className="btn btn-cap btn-sm">
                                See the trends
                              </button>
                            </div>
                          </Tilt>
                        </div>

                        {keyResults.length > 0 && (
                          <div className="sheet p-5">
                            <div className="flex items-center justify-between gap-3">
                              <div>
                                <h2 className="text-[17px] font-medium">Latest results on their own ranges</h2>
                                <p className="text-[12.5px] text-ink-2 mt-0.5">
                                  Marker = your value. Blue = the range printed on that report.
                                </p>
                              </div>
                              <button
                                onClick={() => setTab("trends")}
                                className="btn btn-round shrink-0"
                                title="Open Trends"
                                aria-label="Open Trends"
                              >
                                <ArrowUpRight className="w-4 h-4" />
                              </button>
                            </div>
                            <div className="mt-4 grid gap-3 sm:grid-cols-3">
                              {keyResults.map(({ s, p }) => (
                                <Tilt key={s.canonical_code} className="tile p-4" max={9}>
                                  <div className="text-[14px] font-medium truncate" title={s.display_name}>
                                    {s.display_name}
                                  </div>
                                  <div className="flex flex-wrap items-end justify-between gap-x-2 gap-y-1.5 mt-3">
                                    <div className="readout text-[24px] whitespace-nowrap">
                                      {fmtNum(p.canonical_value as number)}
                                      <span className="text-[12px] text-ink-2 ml-1 tracking-normal">
                                        {p.canonical_unit}
                                      </span>
                                    </div>
                                    <FlagChip flag={p.flag_status} />
                                  </div>
                                  <RangeBar
                                    value={p.canonical_value as number}
                                    low={p.canonical_ref_low as number}
                                    high={p.canonical_ref_high as number}
                                    className="mt-3"
                                  />
                                </Tilt>
                              ))}
                            </div>
                          </div>
                        )}

                        <div className="grid gap-4 lg:gap-5 sm:grid-cols-[1.1fr_1fr]">
                          <Tilt className="sheet p-5 flex flex-col">
                            <div className="flex items-start justify-between gap-3">
                              <div>
                                <h2 className="text-[17px] font-medium">Inside their report's range</h2>
                                <p className="text-[12.5px] text-ink-2 mt-0.5">Latest result of each scored test</p>
                              </div>
                              <button
                                onClick={() => setTab("trends")}
                                className="btn btn-round shrink-0"
                                title="Open Trends"
                                aria-label="Open Trends"
                              >
                                <ArrowUpRight className="w-4 h-4" />
                              </button>
                            </div>
                            <div className="max-w-[300px] w-full mx-auto mt-2">
                              <TickGauge value={inRange} total={scored.length}>
                                <div className="readout text-[48px]">
                                  {inRange}
                                  <span className="text-[16px] text-ink-2 ml-1.5 tracking-normal">of {scored.length}</span>
                                </div>
                                <div className="text-[12.5px] text-ink-2 mt-1.5">tests in range</div>
                              </TickGauge>
                            </div>
                            <p className="text-[12px] text-ink-2 mt-auto">Unscored and non-numeric tests are not counted.</p>
                          </Tilt>
                          <div className="flex flex-col gap-4 lg:gap-5">
                            <Tilt className="sheet p-5 flex-1">
                              <div className="flex items-start justify-between gap-2">
                                <div className="text-[15px] font-medium">Out of range 2+ times</div>
                                <span className="pill pill-quiet">Across reports</span>
                              </div>
                              <div className="flex items-end justify-between gap-2 mt-3">
                                <div className="readout text-[32px]">{snapshot!.persistent_flags.length}</div>
                                <div className="text-[12.5px] text-ink-2 pb-1">{`of ${testsTracked} tests`}</div>
                              </div>
                              <div className="range-track mt-3" aria-hidden="true">
                                <div
                                  className="range-fill"
                                  style={{ left: 0, right: `${100 - (testsTracked ? (snapshot!.persistent_flags.length / testsTracked) * 100 : 0)}%` }}
                                />
                              </div>
                            </Tilt>
                            <Tilt className="sheet p-5 flex-1">
                              <div className="flex items-start justify-between gap-2">
                                <div className="text-[15px] font-medium">Not in the latest report</div>
                                <span className="pill pill-quiet">Not tested, not zero</span>
                              </div>
                              <div className="flex items-end justify-between gap-2 mt-3">
                                <div className="readout text-[32px]">{snapshot!.not_measured_in_latest.length}</div>
                                <div className="text-[12.5px] text-ink-2 pb-1">{`of ${testsTracked} tests`}</div>
                              </div>
                              <div className="range-track mt-3" aria-hidden="true">
                                <div
                                  className="range-fill"
                                  style={{ left: 0, right: `${100 - (testsTracked ? (snapshot!.not_measured_in_latest.length / testsTracked) * 100 : 0)}%` }}
                                />
                              </div>
                            </Tilt>
                          </div>
                        </div>
                      </>
                    ) : (
                      <div className="sheet p-6 sm:p-8 flex-1 flex flex-col justify-center">
                        <h2 className="h-section">Your results will show up here</h2>
                        <p className="text-[14px] text-ink-2 mt-2 max-w-[44ch] leading-relaxed">
                          Load the sample reports below, or upload your own lab PDF. Each result gets a card on the range
                          printed on its own report.
                        </p>
                        <div className="mt-6 grid grid-cols-3 gap-3" aria-hidden="true">
                          {[0, 1, 2].map((i) => (
                            <div key={i} className="rounded-[18px] border border-dashed border-ink/15 p-4">
                              <div className="h-3 w-2/3 rounded-full bg-ink/[0.06]" />
                              <div className="h-6 w-1/2 rounded-full bg-ink/[0.06] mt-3" />
                              <div className="range-track mt-4" />
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="px-1 sm:px-2 pt-2">
                  <RisingTitle text={hero.title} className="h-display text-[clamp(28px,3vw,40px)] max-w-[24ch]" />
                  <motion.p
                    className="mt-2 text-[15px] text-ink-2 leading-relaxed max-w-[62ch]"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ type: "tween", delay: 0.15, duration: 0.3 }}
                  >
                    {hero.lead}
                  </motion.p>
                </div>
              )}
            </motion.section>
          </AnimatePresence>

          {/* Main */}
          <main className="px-3 sm:px-6 pb-6 flex-1 [perspective:1600px]">
            {backendOffline && (
              <div className="note note-high mb-5 text-[14px]">
                <strong>Can't reach the LabLens server on 127.0.0.1:8000.</strong> Start it with{" "}
                <code>uvicorn backend.main:app --reload</code>, then refresh this page.
              </div>
            )}

            <AnimatePresence mode="wait" initial={false}>
              <motion.div
                key={tab}
                initial={{ opacity: 0, y: 18, rotateX: 7 }}
                animate={{
                  opacity: 1,
                  y: 0,
                  rotateX: 0,
                  transition: { type: "tween", duration: 0.3, ease: [0.22, 1, 0.36, 1] },
                }}
                style={{ transformOrigin: "50% 0%" }}
                exit={{ opacity: 0, y: -6, transition: { duration: 0.15 } }}
              >
                {tab === "ingest" && (
                  <IngestTab
                    fixtures={fixtures}
                    registry={registry}
                    onDataChanged={refreshAll}
                    onNavigateTrends={() => setTab("trends")}
                  />
                )}
                {tab === "trends" && <TrendsTab snapshot={snapshot} onGoIngest={() => setTab("ingest")} />}
                {tab === "qa" && <QATab onTelemetryUpdated={refreshAll} />}
                {tab === "telemetry" && <TelemetryTab telemetry={telemetry} />}
              </motion.div>
            </AnimatePresence>
          </main>

          <footer className="mx-3 sm:mx-6 border-t border-line">
            <div className="py-4 flex flex-wrap items-center justify-between gap-3 text-[13px] text-ink-2">
              <p className="max-w-[70ch]">
                LabLens records measurements and prepares questions for your clinician. It does not diagnose or give
                medical advice.
              </p>
              <p>{health ? `Model: ${health.provider}/${health.model}` : "Model: not connected"}</p>
              <p>Build at Damco Challenge, Track A</p>
            </div>
          </footer>
        </div>
      </div>
    </MotionConfig>
  );
}
