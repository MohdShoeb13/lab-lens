import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileWarning,
  ShieldCheck,
  Sparkles,
  Upload,
  XCircle,
} from "lucide-react";
import { api, ApiError } from "../api";
import type {
  CommitSummary,
  FixtureItem,
  RegistryAssay,
  RowDecision,
  RowOverride,
  StagedImportResponse,
} from "../types";
import { motion } from "motion/react";
import { FlagChip, Spinner } from "../ui";

interface Props {
  fixtures: FixtureItem[];
  registry: RegistryAssay[];
  onDataChanged: () => Promise<void>;
  onNavigateTrends: () => void;
}

export const IngestTab: React.FC<Props> = ({
  fixtures,
  registry,
  onDataChanged,
  onNavigateTrends,
}) => {
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState<StagedImportResponse | null>(null);
  const [overrides, setOverrides] = useState<Record<string, RowOverride>>({});
  const [errorBox, setErrorBox] = useState<{ code: string; message: string } | null>(null);
  const [commitSummary, setCommitSummary] = useState<CommitSummary | null>(null);
  const [demoNotice, setDemoNotice] = useState<string | null>(null);

  const initOverrides = (staged: StagedImportResponse) => {
    const map: Record<string, RowOverride> = {};
    for (const row of staged.rows) {
      map[row.row_id] = {
        row_id: row.row_id,
        decision: row.decision,
        canonical_code: row.canonical_code,
        raw_unit: row.raw_unit,
      };
    }
    setOverrides(map);
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setErrorBox(null);
    setCommitSummary(null);
    setDemoNotice(null);
    try {
      const staged = await api.uploadPdf(file);
      setStage(staged);
      initOverrides(staged);
      await onDataChanged();
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorBox({ code: err.code, message: err.message });
      } else {
        setErrorBox({ code: "UPLOAD_ERROR", message: String(err) });
      }
      setStage(null);
      await onDataChanged();
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  const handleStageFixture = async (filename: string) => {
    setBusy(true);
    setErrorBox(null);
    setCommitSummary(null);
    setDemoNotice(null);
    try {
      const staged = await api.stageFixture(filename);
      setStage(staged);
      initOverrides(staged);
      await onDataChanged();
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorBox({ code: err.code, message: err.message });
      } else {
        setErrorBox({ code: "FIXTURE_ERROR", message: String(err) });
      }
      setStage(null);
      await onDataChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleLoadAllDemo = async () => {
    setBusy(true);
    setErrorBox(null);
    setCommitSummary(null);
    setStage(null);
    try {
      const res = await api.loadAllDemo();
      const preserved = res.loaded.reduce((acc, x) => acc + x.observations_preserved_from_overwrite, 0);
      const inserted = res.loaded.reduce((acc, x) => acc + x.observations_inserted, 0);
      setDemoNotice(
        `Loaded & committed 3 chronological synthetic reports (Jan 2024 → Oct 2024 → Jul 2026): ${inserted} observations inserted, ${preserved} full-report rows protected from trend-column overwrite.`
      );
      await onDataChanged();
    } catch (err) {
      setErrorBox({ code: "DEMO_LOAD_ERROR", message: String(err) });
    } finally {
      setBusy(false);
    }
  };

  const updateOverride = (rowId: string, patch: Partial<RowOverride>) => {
    setOverrides((prev) => ({
      ...prev,
      [rowId]: { ...(prev[rowId] || { row_id: rowId, decision: "approved" }), ...patch },
    }));
  };

  const handleCommit = async () => {
    if (!stage) return;
    setBusy(true);
    setErrorBox(null);
    try {
      const summary = await api.commitStage(stage.stage_id, Object.values(overrides));
      setCommitSummary(summary);
      setStage((prev) => (prev ? { ...prev, status: "committed" } : null));
      await onDataChanged();
    } catch (err) {
      setErrorBox({ code: "COMMIT_ERROR", message: String(err) });
    } finally {
      setBusy(false);
    }
  };

  const sortedRows = useMemo(() => {
    if (!stage) return [];
    // Put needs_review rows at top so reviewer sees HITL gates immediately
    return [...stage.rows].sort((a, b) => {
      const rank = (d: RowDecision) => (d === "needs_review" ? 0 : d === "approved" ? 1 : 2);
      return rank(a.decision) - rank(b.decision);
    });
  }, [stage]);

  const approvedCount = Object.values(overrides).filter((o) => o.decision === "approved").length;

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-[0.9fr_1.6fr] gap-5">
        {/* Upload */}
        <div className="sheet p-6 flex flex-col gap-5">
          <div>
            <h2 className="h-section">Upload a lab report</h2>
            <p className="text-[14px] text-ink-2 mt-2 leading-relaxed">
              We pull the text out with <code>pdfplumber</code>, strip personal details, then check every value
              before anything is saved.
            </p>
          </div>
          <label className="group flex-1 min-h-[180px] flex flex-col items-center justify-center text-center rounded-[22px] border-2 border-dashed border-[var(--cap)] bg-[var(--tint)] hover:bg-[color-mix(in_srgb,var(--cap)_22%,white)] px-5 py-7 cursor-pointer transition-colors focus-within:outline focus-within:outline-3 focus-within:outline-[var(--cap-deep)]">
            <span className="w-14 h-14 rounded-full bg-[var(--cap)] flex items-center justify-center mb-3 transition-transform group-hover:-translate-y-1">
              {busy ? <Spinner className="w-6 h-6 text-ink" /> : <Upload className="w-6 h-6 text-ink" />}
            </span>
            <span className="text-[16px] font-bold">{busy ? "Reading your report…" : "Choose a PDF"}</span>
            <span className="text-[13px] text-ink-2 mt-1">Scanned or damaged PDFs are rejected, never guessed.</span>
            <input type="file" accept=".pdf" onChange={handleUpload} disabled={busy} className="sr-only" />
          </label>
        </div>

        {/* Sample reports */}
        <div className="sheet p-6">
          <div className="flex flex-wrap items-start justify-between gap-4 mb-5">
            <div className="max-w-[54ch]">
              <h2 className="h-section flex items-center gap-2">
                <Sparkles className="w-5 h-5 text-[var(--cap-deep)]" /> Try the sample reports
              </h2>
              <p className="text-[14px] text-ink-2 mt-2 leading-relaxed">
                Synthetic reports with no real patient data. Three tell one story from 2024 to 2026. Two show what
                happens when something is wrong.
              </p>
            </div>
            <button onClick={handleLoadAllDemo} disabled={busy} className="btn btn-ink">
              {busy && <Spinner />} Load all 3 reports
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {fixtures.map((f) => (
              <button
                key={f.filename}
                onClick={() => handleStageFixture(f.filename)}
                disabled={busy}
                className={`tile text-left p-4 cursor-pointer disabled:opacity-50 ${
                  f.is_failure_fixture ? "!bg-low-bg/50 hover:!bg-low-bg !border-transparent" : ""
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="text-[14px] font-bold [overflow-wrap:anywhere]">
                    {/* Allow line breaks after underscores so long names wrap between words */}
                    {f.filename.split("_").map((part, i, all) => (
                      <React.Fragment key={i}>
                        {part}
                        {i < all.length - 1 && (
                          <>
                            _<wbr />
                          </>
                        )}
                      </React.Fragment>
                    ))}
                  </span>
                  <span className={f.is_failure_fixture ? "pill pill-low" : "pill pill-cap"}>
                    {f.is_failure_fixture ? "Failure test" : "Sample"}
                  </span>
                </div>
                <p className="text-[13px] text-ink-2 mt-1.5 leading-snug">{f.description}</p>
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Demo Bulk Load Notice */}
      {demoNotice && (
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          className="note note-ok flex flex-wrap items-center justify-between gap-3"
        >
          <div className="flex items-start gap-2.5">
            <CheckCircle2 className="w-5 h-5 text-ok shrink-0 mt-0.5" />
            <p className="text-[14px] leading-relaxed">{demoNotice}</p>
          </div>
          <button onClick={onNavigateTrends} className="btn btn-ink">
            See the trends
          </button>
        </motion.div>
      )}

      {/* Fail-Closed Error Callout */}
      {errorBox && (
        <motion.div
          initial={{ opacity: 0, x: -6 }}
          animate={{ opacity: 1, x: [0, -6, 6, -3, 0] }}
          transition={{ duration: 0.45 }}
          className="note note-high flex items-start gap-3"
          role="alert"
        >
          <FileWarning className="w-5 h-5 text-high shrink-0 mt-0.5" />
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[15px] font-bold">Report rejected</span>
              <span className="pill bg-white text-high font-mono">{errorBox.code}</span>
            </div>
            <p className="text-[14px] mt-1">{errorBox.message}</p>
            <p className="text-[13px] text-ink-2 mt-1">
              Recorded in local telemetry as a failed ingest. No AI tokens were spent on it.
            </p>
          </div>
        </motion.div>
      )}

      {/* Commit Summary Banner */}
      {commitSummary && (
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          className="note note-cap flex flex-wrap items-center justify-between gap-3"
        >
          <div className="text-[14px] space-y-1">
            <p className="font-bold flex items-center gap-1.5">
              <CheckCircle2 className="w-4.5 h-4.5 text-ok" /> Saved to your history
            </p>
            <p className="text-ink-2">
              Added <strong className="text-ink">{commitSummary.observations_inserted}</strong>, upgraded{" "}
              <strong className="text-ink">{commitSummary.observations_upgraded}</strong>, protected from trend-column
              overwrite <strong className="text-ink">{commitSummary.observations_preserved_from_overwrite}</strong>,
              skipped <strong className="text-ink">{commitSummary.observations_skipped}</strong>.
            </p>
          </div>
          <button onClick={onNavigateTrends} className="btn btn-ink">
            See the trends
          </button>
        </motion.div>
      )}

      {/* Staged Import HITL Review Queue */}
      {stage && (
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="sheet overflow-hidden"
        >
          <div className="p-6 flex flex-wrap items-end justify-between gap-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2.5 flex-wrap">
                <h3 className="h-section">
                  {stage.lab_name}, {stage.package_name}
                </h3>
                <span className="pill pill-ink">{stage.collection_date}</span>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
                <span className="pill pill-cap">
                  <ShieldCheck className="w-3.5 h-3.5" />
                  {stage.redaction.total_redactions} personal details removed before AI
                </span>
                <span className="pill pill-quiet">{stage.auto_approved_count} auto-approved</span>
                <span className={stage.needs_review_count > 0 ? "pill pill-low" : "pill pill-quiet"}>
                  {stage.needs_review_count} need your review
                </span>
                <span className="text-ink-2">
                  <code>{stage.filename}</code> read by{" "}
                  <code>
                    {stage.provider}/{stage.model}
                  </code>
                </span>
              </div>
            </div>

            <button
              onClick={handleCommit}
              disabled={busy || stage.status === "committed" || approvedCount === 0}
              className="btn btn-ink"
            >
              {busy && <Spinner />}
              {stage.status === "committed"
                ? "Saved"
                : `Save ${approvedCount} approved ${approvedCount === 1 ? "result" : "results"}`}
            </button>
          </div>

          <div className="overflow-x-auto scroll-thin">
            <table className="data-table">
              <thead>
                <tr>
                  <th className="!pl-6">Test and source</th>
                  <th>Value</th>
                  <th>Reference range</th>
                  <th>Checks</th>
                  <th>Decision</th>
                </tr>
              </thead>
              <tbody>
                {sortedRows.map((row) => {
                  const ov = overrides[row.row_id] || {
                    row_id: row.row_id,
                    decision: row.decision,
                    canonical_code: row.canonical_code,
                    raw_unit: row.raw_unit,
                  };
                  const isFlagged = row.issues.some((i) => i.severity === "blocking");
                  return (
                    <tr
                      key={row.row_id}
                      className={isFlagged ? "bg-low-bg/45" : "hover:bg-[var(--tint)]"}
                    >
                      <td className="!pl-6 max-w-[280px]">
                        <div className="font-bold text-[14px]">{row.raw_test_name}</div>
                        <div className="text-[12px] text-ink-2 mt-1 flex items-center gap-1.5 flex-wrap">
                          <span>{row.observation_date}</span>
                          <span className={row.source_kind === "full_report" ? "pill pill-quiet" : "pill pill-unscored"}>
                            {row.source_kind === "full_report" ? "Full report" : "Trend column"}
                          </span>
                          {row.evidence_verified && (
                            <span className="text-ok font-semibold">✓ found on page {row.source_page}</span>
                          )}
                        </div>
                        <div
                          className="text-[11.5px] font-mono text-ink-2 mt-1.5 truncate border-l-2 border-[var(--cap)] pl-2"
                          title={row.evidence_snippet}
                        >
                          "{row.evidence_snippet}"
                        </div>
                      </td>

                      <td>
                        <div className="font-bold text-[14px] whitespace-nowrap">
                          {row.raw_value} <span className="font-medium text-ink-2">{row.raw_unit}</span>
                        </div>
                        {row.unit_converted && row.canonical_value !== null && (
                          <div className="text-[12px] text-ink-2 mt-0.5">
                            = {row.canonical_value} {row.canonical_unit} (converted)
                          </div>
                        )}
                      </td>

                      <td>
                        <div className="whitespace-nowrap">
                          {row.raw_ref_interval || <span className="italic text-ink-2">Not printed</span>}
                        </div>
                        <FlagChip flag={row.flag_status} className="mt-1.5" />
                      </td>

                      <td className="max-w-[340px]">
                        {row.issues.length === 0 ? (
                          <span className="text-ok text-[13px] font-semibold flex items-center gap-1">
                            <CheckCircle2 className="w-4 h-4" />
                            Matched to <code>{row.canonical_code}</code>
                          </span>
                        ) : (
                          <div className="space-y-1.5">
                            {row.issues.map((iss, idx) => (
                              <div key={idx} className="text-[12.5px] flex items-start gap-1.5">
                                <AlertTriangle
                                  className={`w-4 h-4 shrink-0 mt-0.5 ${
                                    iss.severity === "blocking" ? "text-low" : "text-ink-2"
                                  }`}
                                />
                                <div>
                                  <span className="font-bold">{iss.code}:</span>{" "}
                                  <span className="text-ink-2">{iss.message}</span>
                                </div>
                              </div>
                            ))}

                            {/* Inline HITL Disambiguation Controls */}
                            {isFlagged && stage.status !== "committed" && (
                              <div className="pt-1.5 flex flex-wrap gap-2">
                                {row.issues.some((i) => i.code === "AMBIGUOUS_ASSAY" || i.code === "UNMAPPED_ASSAY") && (
                                  <select
                                    value={ov.canonical_code || ""}
                                    onChange={(e) =>
                                      updateOverride(row.row_id, {
                                        canonical_code: e.target.value || null,
                                        decision: e.target.value ? "approved" : "needs_review",
                                      })
                                    }
                                    className="field text-[13px] px-2.5 py-1.5"
                                  >
                                    <option value="">Choose the test…</option>
                                    {registry.map((a) => (
                                      <option key={a.code} value={a.code}>
                                        {a.display_name} ({a.canonical_unit || "qual"})
                                      </option>
                                    ))}
                                  </select>
                                )}

                                {row.issues.some((i) => i.code === "UNKNOWN_UNIT") && (
                                  <input
                                    type="text"
                                    value={ov.raw_unit || ""}
                                    onChange={(e) =>
                                      updateOverride(row.row_id, {
                                        raw_unit: e.target.value,
                                        decision: "approved",
                                      })
                                    }
                                    placeholder="Correct unit, e.g. mmol/L"
                                    className="field text-[13px] px-2.5 py-1.5 w-48"
                                  />
                                )}
                              </div>
                            )}
                          </div>
                        )}
                      </td>

                      <td>
                        <div className="flex items-center gap-1.5">
                          <button
                            onClick={() => updateOverride(row.row_id, { decision: "approved" })}
                            disabled={stage.status === "committed"}
                            aria-pressed={ov.decision === "approved"}
                            className={`btn btn-sm ${
                              ov.decision === "approved" ? "bg-ok text-white" : "btn-ghost"
                            }`}
                          >
                            Approve
                          </button>
                          <button
                            onClick={() => updateOverride(row.row_id, { decision: "rejected" })}
                            disabled={stage.status === "committed"}
                            aria-pressed={ov.decision === "rejected"}
                            className={`btn btn-sm ${
                              ov.decision === "rejected" ? "bg-high text-white" : "btn-ghost"
                            }`}
                          >
                            <XCircle className="w-3.5 h-3.5" /> Skip
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </motion.div>
      )}
    </div>
  );
};
