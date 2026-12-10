import React, { useCallback, useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";
import { AnimatePresence, MotionConfig, motion, preloadFeatures } from "motion/react";
import { api } from "./api";
import { IngestTab } from "./components/IngestTab";
import { QATab } from "./components/QATab";
import { SampleRack } from "./components/SampleRack";
import { TelemetryTab } from "./components/TelemetryTab";
import { TrendsTab } from "./components/TrendsTab";
import type {
  FixtureItem,
  HealthInfo,
  LongitudinalSnapshot,
  RegistryAssay,
  TelemetrySummary,
} from "./types";
import { FlagChip, TAB_THEME } from "./ui";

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
  <svg viewBox="0 0 24 24" className="w-6 h-6" aria-hidden="true">
    <rect x="7" y="2" width="10" height="5" rx="1.5" fill="var(--cap)" style={{ transition: "fill .5s" }} />
    <path d="M8 7h8v11a4 4 0 0 1-8 0z" fill="#fff" stroke="#1b1530" strokeWidth="1.6" />
    <path d="M8.8 13h6.4v5a3.2 3.2 0 0 1-6.4 0z" fill="var(--cap)" style={{ transition: "fill .5s" }} />
  </svg>
);

/** Headline that rises in word by word whenever it changes. */
const RisingTitle: React.FC<{ text: string; className: string }> = ({ text, className }) => (
  <h1 className={className} aria-label={text}>
    {text.split(" ").map((w, i) => (
      <span key={i} className="inline-block overflow-hidden align-bottom pb-[0.18em] -mb-[0.18em]" aria-hidden="true">
        <motion.span
          className="inline-block"
          initial={{ y: "105%" }}
          animate={{ y: 0 }}
          transition={{ type: "tween", duration: 0.42, ease: [0.22, 1, 0.36, 1], delay: i * 0.03 }}
        >
          {w}
          {" "}
        </motion.span>
      </span>
    ))}
  </h1>
);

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

  const tabs: Array<{ id: TabId; label: string }> = [
    { id: "ingest", label: "Ingest & review" },
    { id: "trends", label: "Trends" },
    { id: "qa", label: "Doctor prep" },
    { id: "telemetry", label: "System health" },
  ];

  const theme = TAB_THEME[tab];
  const compact = tab !== "ingest";
  const hero = HERO[tab];

  // Real results to float around the rack.
  const persistent = snapshot?.persistent_flags[0];
  const steady = snapshot?.series.find((s) => s.latest_flag === "normal" && s.measured_count >= 3);
  const steadyLatest = steady?.points[steady.points.length - 1];
  const flips = snapshot?.interval_drift_events.filter((e) => e.retroactive_flip_prevented).length ?? 0;
  const hasData = !!snapshot && snapshot.series.length > 0;

  return (
    <MotionConfig reducedMotion="user">
      <div
        className="min-h-screen flex flex-col transition-colors duration-500"
        style={
          {
            "--cap": theme.cap,
            "--cap-deep": theme.deep,
            "--tint": theme.tint,
            backgroundColor: theme.tint,
          } as React.CSSProperties
        }
      >
        {/* Top bar */}
        <header className="sticky top-0 z-40 bg-white/80 backdrop-blur-md border-b border-line">
          <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-2.5 flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="flex items-center gap-2 mr-auto">
              <TubeMark />
              <span className="text-[19px] font-extrabold tracking-[-0.03em]">LabLens</span>
            </div>

            <nav
              aria-label="Sections"
              className="order-last md:order-none w-full md:w-auto flex gap-1 p-1 rounded-full bg-white border border-line overflow-x-auto [scrollbar-width:none]"
            >
              {tabs.map((t) => {
                const active = tab === t.id;
                return (
                  <button
                    key={t.id}
                    onClick={() => setTab(t.id)}
                    aria-current={active ? "page" : undefined}
                    className="relative shrink-0 px-4 py-2 rounded-full text-[14px] font-semibold cursor-pointer"
                  >
                    {active && (
                      <motion.span
                        layoutId="nav-pill"
                        className="absolute inset-0 rounded-full"
                        style={{ backgroundColor: theme.cap }}
                        transition={{ type: "spring", stiffness: 420, damping: 34 }}
                      />
                    )}
                    <span className={`relative flex items-center gap-2 ${active ? "text-ink" : "text-ink-2 hover:text-ink"}`}>
                      <span
                        className="w-2 h-2 rounded-full ring-2 ring-white"
                        style={{ backgroundColor: TAB_THEME[t.id].cap }}
                        aria-hidden="true"
                      />
                      {t.label}
                    </span>
                  </button>
                );
              })}
            </nav>

            <div className="flex items-center gap-2">
              <span
                className="hidden sm:inline-flex items-center gap-2 text-[13px] font-semibold text-ink-2 px-3 py-2"
                title={health ? `${health.provider}/${health.model}` : undefined}
              >
                <span className={`w-2 h-2 rounded-full ${backendOffline ? "bg-high-dot" : "bg-ok-dot"}`} />
                {backendOffline ? "Offline" : health ? `${health.observations_count} results stored` : "Connecting"}
              </span>
              <button onClick={handleReset} title="Reset local SQLite database" className="btn btn-ghost btn-sm">
                <RotateCcw className="w-3.5 h-3.5" /> Reset
              </button>
            </div>
          </div>
        </header>

        {/* Hero */}
        <section className="max-w-[1360px] w-full mx-auto px-4 sm:px-6">
          <div
            className={`grid items-center gap-8 lg:grid-cols-[1.15fr_1fr] ${
              compact ? "pt-8 pb-6" : "pt-12 pb-10 lg:pt-16 lg:pb-14"
            }`}
          >
            <div>
              <AnimatePresence mode="wait" initial={true}>
                <motion.div key={tab} exit={{ opacity: 0, y: -8, transition: { duration: 0.15 } }}>
                  <RisingTitle
                    text={hero.title}
                    className={`h-display max-w-[15ch] ${
                      compact ? "text-[clamp(38px,4.6vw,64px)]" : "text-[clamp(52px,7.2vw,108px)]"
                    }`}
                  />
                  <motion.p
                    className={`text-ink-2 max-w-[52ch] leading-relaxed ${compact ? "mt-3 text-[15px]" : "mt-6 text-[17px]"}`}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ type: "tween", delay: 0.15, duration: 0.3 }}
                  >
                    {hero.lead}
                  </motion.p>
                </motion.div>
              </AnimatePresence>
            </div>

            <div className="relative">
              <SampleRack snapshot={snapshot} compact={compact}>
                {/* Floating result cards, drawn from real data, pinned to the edges of the tube group */}
                {hasData && !compact && (
                  <div className="hidden xl:block" aria-hidden="true">
                    {persistent && (
                      <div
                        className="float-a absolute right-full mr-6 top-2 z-20 bg-white rounded-2xl border border-line px-3.5 py-2.5 whitespace-nowrap"
                        style={{ "--r": "-3deg" } as React.CSSProperties}
                      >
                        <div className="text-[12px] text-ink-2 font-semibold">{persistent.display_name}</div>
                        <div className="flex items-center gap-2 mt-0.5">
                          <span className="text-[18px] font-bold">
                            {persistent.latest_value}
                            <span className="text-[12px] text-ink-2 font-semibold ml-1">{persistent.latest_unit}</span>
                          </span>
                          <FlagChip flag={persistent.latest_flag} />
                        </div>
                      </div>
                    )}
                    {flips > 0 && (
                      <div
                        className="float-c absolute right-full mr-10 bottom-[34%] z-20 rounded-2xl px-3.5 py-2.5 bg-ink text-white whitespace-nowrap"
                        style={{ "--r": "2deg" } as React.CSSProperties}
                      >
                        <div className="text-[22px] font-extrabold leading-none">{flips}</div>
                        <div className="text-[12px] font-semibold text-white/80 mt-0.5">false flags prevented</div>
                      </div>
                    )}
                    {steady && steadyLatest && (
                      <div
                        className="float-b hidden min-[1480px]:block absolute left-full ml-6 top-[18%] z-20 bg-white rounded-2xl border border-line px-3.5 py-2.5 whitespace-nowrap"
                        style={{ "--r": "2.5deg" } as React.CSSProperties}
                      >
                        <div className="text-[12px] text-ink-2 font-semibold">{steady.display_name}</div>
                        <div className="flex items-center gap-2 mt-0.5">
                          <span className="text-[18px] font-bold">
                            {steadyLatest.raw_value}
                            <span className="text-[12px] text-ink-2 font-semibold ml-1">{steadyLatest.raw_unit}</span>
                          </span>
                          <FlagChip flag={steady.latest_flag} />
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </SampleRack>
            </div>
          </div>
        </section>

        {/* Main */}
        <main className="max-w-[1360px] w-full mx-auto px-4 sm:px-6 pb-12 flex-1">
          {backendOffline && (
            <div className="note note-high mb-5 text-[14px]">
              <strong>Can't reach the LabLens server on 127.0.0.1:8000.</strong> Start it with{" "}
              <code>uvicorn backend.main:app --reload</code>, then refresh this page.
            </div>
          )}

          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={tab}
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0, transition: { type: "tween", duration: 0.25, ease: [0.22, 1, 0.36, 1] } }}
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

        <footer className="border-t border-line bg-white/60">
          <div className="max-w-[1360px] mx-auto px-4 sm:px-6 py-5 flex flex-wrap items-center justify-between gap-3 text-[13px] text-ink-2">
            <p className="max-w-[70ch]">
              LabLens records measurements and prepares questions for your clinician. It does not diagnose or give
              medical advice.
            </p>
            <p>{health ? `Model: ${health.provider}/${health.model}` : "Model: not connected"}</p>
            <p>Build at Damco Challenge, Track A</p>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
}
