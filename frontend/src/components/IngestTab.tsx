import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileWarning,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { api, ApiError } from "../api";
import type {
  CommitSummary,
  FixtureItem,
  LongitudinalSnapshot,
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
  reports: LongitudinalSnapshot["reports"];
  onDataChanged: () => Promise<void>;
  onNavigateTrends: () => void;
}

export const IngestTab: React.FC<Props> = ({
  fixtures,
  registry,
  reports,
  onDataChanged,
  onNavigateTrends,
}) => {
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [stage, setStage] = useState<StagedImportResponse | null>(null);
  const [overrides, setOverrides] = useState<Record<string, RowOverride>>({});
  const [expandedSnippets, setExpandedSnippets] = useState<Record<string, boolean>>({});
  const [errorBox, setErrorBox] = useState<{ code: string; message: string } | null>(null);
  const [commitSummary, setCommitSummary] = useState<CommitSummary | null>(null);
  const [demoNotice, setDemoNotice] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<LongitudinalSnapshot["reports"][number] | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const deleteDialogRef = useRef<HTMLDialogElement>(null);
  const deleteCancelRef = useRef<HTMLButtonElement>(null);
  const deleteTriggerRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    const dialog = deleteDialogRef.current;
    if (!dialog) return;
    if (deleteTarget) {
      if (!dialog.open) dialog.showModal();
      deleteCancelRef.current?.focus();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [deleteTarget]);

  const handleConfirmDeleteReport = async () => {
    if (!deleteTarget) return;
    setDeleteBusy(true);
    setErrorBox(null);
    try {
      const res = await api.deleteReport(deleteTarget.report_id);
      setDeleteTarget(null);
      setDemoNotice(
        `Deleted ${deleteTarget.lab_name} (${deleteTarget.collection_date}) and removed ${res.observations_deleted} ${
          res.observations_deleted === 1 ? "result" : "results"
        }.`
      );
      await onDataChanged();
    } catch (err) {
      setDeleteTarget(null);
      setErrorBox({
        code: err instanceof ApiError ? err.code : "DELETE_ERROR",
        message: err instanceof ApiError ? err.message : err instanceof Error ? err.message : String(err),
      });
    } finally {
      setDeleteBusy(false);
    }
  };

  const initOverrides = (staged: StagedImportResponse) => {
    const map: Record<string, RowOverride> = {};
    for (const row of staged.rows) {
      map[row.row_id] = {
        row_id: row.row_id,
        decision: row.decision,
        canonical_code: row.canonical_code,
        raw_unit: row.raw_unit,
        raw_ref_interval: row.raw_ref_interval ?? "",
      };
    }
    setOverrides(map);
    setExpandedSnippets({});
  };

  const uploadFile = async (file: File) => {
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
        setErrorBox({ code: "UPLOAD_ERROR", message: err instanceof Error ? err.message : String(err) });
      }
      setStage(null);
      await onDataChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    await uploadFile(file);
    e.target.value = "";
  };

  const handleDrop = async (e: React.DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    setDragging(false);
    if (busy) return;
    const file = e.dataTransfer.files?.[0];
    if (file) {
      await uploadFile(file);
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
      const duplicates = res.loaded.reduce((acc, x) => acc + (x.observations_duplicates_skipped ?? 0), 0);
      const inserted = res.loaded.reduce((acc, x) => acc + x.observations_inserted, 0);
      const parts = [
        `${inserted} observations inserted`,
        `${preserved} full-report rows protected from trend-column overwrite`,
      ];
      if (duplicates > 0) {
        parts.push(`${duplicates} already up to date`);
      }
      setDemoNotice(
        `Loaded & committed 3 chronological synthetic reports (Jan 2024 → Oct 2024 → Jul 2026): ${parts.join(", ")}.`
      );
      await onDataChanged();
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorBox({ code: err.code, message: err.message });
      } else {
        setErrorBox({ code: "DEMO_LOAD_ERROR", message: err instanceof Error ? err.message : String(err) });
      }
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
    // Send only rows the user actually changed. Sending untouched rows would make the server
    // treat them as human decisions; flagged rows must stay out until someone acts on them.
    const rowsById = new Map(stage.rows.map((r) => [r.row_id, r]));
    const changed = Object.values(overrides).filter((ov) => {
      const row = rowsById.get(ov.row_id);
      return (
        !row ||
        ov.decision !== row.decision ||
        (ov.canonical_code ?? null) !== row.canonical_code ||
        (ov.raw_unit ?? "") !== row.raw_unit ||
        (ov.raw_ref_interval ?? "") !== (row.raw_ref_interval ?? "")
      );
    });
    setBusy(true);
    setErrorBox(null);
    try {
      const summary = await api.commitStage(stage.stage_id, changed);
      setCommitSummary(summary);
      setStage((prev) => (prev ? { ...prev, status: "committed" } : null));
      await onDataChanged();
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorBox({ code: err.code, message: err.message });
      } else {
        setErrorBox({ code: "COMMIT_ERROR", message: err instanceof Error ? err.message : String(err) });
      }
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

  const canApproveRow = (row: StagedImportResponse["rows"][number], ov: RowOverride): boolean => {
    const needsAssay = row.issues.some((i) => i.code === "AMBIGUOUS_ASSAY" || i.code === "UNMAPPED_ASSAY");
    if (needsAssay && !ov.canonical_code) return false;
    const needsUnit = row.issues.some((i) => i.code === "UNKNOWN_UNIT");
    if (needsUnit && (!(ov.raw_unit || "").trim() || (ov.raw_unit || "").trim() === row.raw_unit.trim())) {
      return false;
    }
    const needsRangeEdit = row.issues.some(
      (i) =>
        i.code === "UNPARSED_REFERENCE_INTERVAL" ||
        (i.code === "MISSING_REFERENCE_INTERVAL" && i.severity === "blocking")
    );
    if (needsRangeEdit && (ov.raw_ref_interval ?? "").trim() === (row.raw_ref_interval ?? "").trim()) {
      return false;
    }
    if (row.issues.some((i) => i.code === "UNPARSABLE_VALUE")) {
      return false;
    }
    return true;
  };

  const approvedCount = stage
    ? stage.rows.filter((row) => {
        const ov = overrides[row.row_id];
        return ov && ov.decision === "approved" && canApproveRow(row, ov);
      }).length
    : 0;

  const errorTitle = (code: string): string => {
    if (code === "UNAPPROVABLE_ROWS" || code === "ALREADY_COMMITTED" || code === "COMMIT_ERROR") {
      return "Could not save results";
    }
    if (code === "LLM_PROVIDER_ERROR") {
      return "AI extraction failed";
    }
    if (code === "DELETE_ERROR") {
      return "Could not delete report";
    }
    return "Report rejected";
  };

  const errorFooterNote = (code: string): string => {
    if (code === "UNREADABLE_SCANNED_PDF" || code === "CORRUPTED_PDF" || code === "EMPTY_PDF") {
      return "Recorded in local telemetry as a failed ingest. No AI tokens were spent on it.";
    }
    if (code === "LLM_PROVIDER_ERROR") {
      return "The AI provider could not complete extraction for this report.";
    }
    if (code === "UNAPPROVABLE_ROWS" || code === "ALREADY_COMMITTED" || code === "COMMIT_ERROR") {
      return "No changes were saved. Fix or skip the flagged rows before trying again.";
    }
    if (code === "INVALID_FILE_TYPE" || code === "FILE_TOO_LARGE") {
      return "Rejected before PDF parsing; no AI tokens were used.";
    }
    return "Check the error details above and try again.";
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-[0.9fr_1.6fr] gap-5">
        {/* Upload */}
        <div className="sheet p-6 flex flex-col gap-5">
          <div>
            <h2 className="h-section">Upload a lab report</h2>
            <p className="text-[14px] text-ink-2 mt-2 leading-relaxed">
              We extract text locally, strip personal details, then check every value against its printed line before
              anything is saved.
            </p>
          </div>
          <label
            onDragOver={(e) => {
              e.preventDefault();
              if (!busy) setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            className={`group flex-1 min-h-[180px] flex flex-col items-center justify-center text-center rounded-[22px] border-2 border-dashed px-5 py-7 cursor-pointer transition-colors focus-within:outline focus-within:outline-3 focus-within:outline-[var(--cap-deep)] ${
              dragging
                ? "border-[var(--cap-deep)] bg-[color-mix(in_srgb,var(--cap)_32%,white)]"
                : "border-[var(--cap)] bg-[var(--tint)] hover:bg-[color-mix(in_srgb,var(--cap)_22%,white)]"
            }`}
          >
            <span className="w-14 h-14 rounded-full bg-[var(--cap)] flex items-center justify-center mb-3 transition-transform group-hover:-translate-y-1">
              {busy ? <Spinner className="w-6 h-6 text-ink" /> : <Upload className="w-6 h-6 text-ink" />}
            </span>
            <span className="text-[16px] font-bold" role="status" aria-live="polite">
              {busy ? "Reading your report…" : dragging ? "Drop PDF to upload" : "Choose or drop a PDF"}
            </span>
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
          role="status"
          aria-live="polite"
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
              <span className="text-[15px] font-bold">{errorTitle(errorBox.code)}</span>
              <span className="pill bg-white text-high font-mono">{errorBox.code}</span>
            </div>
            <p className="text-[14px] mt-1">{errorBox.message}</p>
            <p className="text-[13px] text-ink-2 mt-1">{errorFooterNote(errorBox.code)}</p>
          </div>
        </motion.div>
      )}

      {/* Commit Summary Banner */}
      {commitSummary && (
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          className="note note-cap flex flex-wrap items-center justify-between gap-3"
          role="status"
          aria-live="polite"
        >
          <div className="text-[14px] space-y-1">
            <p className="font-bold flex items-center gap-1.5">
              <CheckCircle2 className="w-4.5 h-4.5 text-ok" /> Saved to your history
            </p>
            <p className="text-ink-2">
              Added <strong className="text-ink">{commitSummary.observations_inserted}</strong>, upgraded{" "}
              <strong className="text-ink">{commitSummary.observations_upgraded}</strong>, protected from trend-column
              overwrite <strong className="text-ink">{commitSummary.observations_preserved_from_overwrite}</strong>,
              {(commitSummary.observations_duplicates_skipped ?? 0) > 0 && (
                <>
                  {" "}
                  already up to date{" "}
                  <strong className="text-ink">{commitSummary.observations_duplicates_skipped}</strong>,
                </>
              )}{" "}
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
                        <div className="text-[12px] font-mono text-ink-2 mt-1.5 border-l-2 border-[var(--cap)] pl-2">
                          <div className={expandedSnippets[row.row_id] ? "break-words whitespace-pre-wrap" : "truncate"}>
                            "{row.evidence_snippet}"
                          </div>
                          {row.evidence_snippet.length > 36 && (
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedSnippets((prev) => ({
                                  ...prev,
                                  [row.row_id]: !prev[row.row_id],
                                }))
                              }
                              aria-expanded={!!expandedSnippets[row.row_id]}
                              className="text-[11.5px] font-sans font-medium text-[var(--cap-deep)] underline mt-0.5 cursor-pointer"
                            >
                              {expandedSnippets[row.row_id] ? "Hide source line" : "Show full source line"}
                            </button>
                          )}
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
                                    aria-label={`Test for ${row.raw_test_name}`}
                                    value={ov.canonical_code || ""}
                                    onChange={(e) =>
                                      updateOverride(row.row_id, {
                                        canonical_code: e.target.value || null,
                                        decision: e.target.value ? ov.decision : "needs_review",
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
                                    aria-label={`Unit for ${row.raw_test_name}`}
                                    value={ov.raw_unit || ""}
                                    onChange={(e) =>
                                      updateOverride(row.row_id, {
                                        raw_unit: e.target.value,
                                      })
                                    }
                                    placeholder="Correct unit, e.g. mmol/L"
                                    className="field text-[13px] px-2.5 py-1.5 w-48"
                                  />
                                )}

                                {row.issues.some(
                                  (i) =>
                                    i.code === "UNPARSED_REFERENCE_INTERVAL" ||
                                    (i.code === "MISSING_REFERENCE_INTERVAL" && i.severity === "blocking")
                                ) && (
                                  <input
                                    type="text"
                                    aria-label={`Reference range for ${row.raw_test_name}`}
                                    value={ov.raw_ref_interval ?? ""}
                                    onChange={(e) =>
                                      updateOverride(row.row_id, {
                                        raw_ref_interval: e.target.value,
                                      })
                                    }
                                    placeholder="Range, e.g. 0 - 40 (or blank for unscored)"
                                    className="field text-[13px] px-2.5 py-1.5 w-64"
                                  />
                                )}
                              </div>
                            )}
                          </div>
                        )}
                      </td>

                      <td>
                        <div className="flex items-center gap-1.5" role="group" aria-label={`Decision for ${row.raw_test_name}`}>
                          <button
                            type="button"
                            onClick={() => updateOverride(row.row_id, { decision: "approved" })}
                            disabled={stage.status === "committed" || !canApproveRow(row, ov)}
                            aria-pressed={ov.decision === "approved"}
                            aria-label={`Approve ${row.raw_test_name}`}
                            title={
                              !canApproveRow(row, ov)
                                ? "Resolve the blocking test or unit issue before approving"
                                : undefined
                            }
                            className={`btn btn-sm ${
                              ov.decision === "approved" && canApproveRow(row, ov) ? "bg-ok text-white" : "btn-ghost"
                            }`}
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => updateOverride(row.row_id, { decision: "rejected" })}
                            disabled={stage.status === "committed"}
                            aria-pressed={ov.decision === "rejected"}
                            aria-label={`Skip ${row.raw_test_name}`}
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

      {/* Saved Reports List with Single-Report Delete (N10 / B9) */}
      {reports.length > 0 && (
        <div className="sheet overflow-hidden">
          <div className="p-6 pb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="h-section">Saved reports ({reports.length})</h2>
              <p className="text-[14px] text-ink-2 mt-1">
                Remove a single bad import without wiping the rest of your history.
              </p>
            </div>
          </div>
          <div className="overflow-x-auto scroll-thin">
            <table className="data-table">
              <thead>
                <tr>
                  <th className="!pl-6">Date</th>
                  <th>Lab and package</th>
                  <th>Source</th>
                  <th className="text-right !pr-6">Action</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((r) => (
                  <tr key={r.report_id} className="hover:bg-[var(--tint)]">
                    <td className="!pl-6 font-bold whitespace-nowrap">{r.collection_date}</td>
                    <td>
                      <div className="font-semibold">{r.lab_name}</div>
                      <div className="text-[12.5px] text-ink-2">{r.package_name}</div>
                    </td>
                    <td>
                      <span className={r.source_kind === "full_report" ? "pill pill-quiet" : "pill pill-unscored"}>
                        {r.source_kind === "full_report" ? "Full report" : "Trend column"}
                      </span>
                    </td>
                    <td className="text-right !pr-6">
                      <button
                        type="button"
                        onClick={(e) => {
                          deleteTriggerRef.current = e.currentTarget;
                          setDeleteTarget(r);
                        }}
                        aria-label={`Delete ${r.lab_name} report from ${r.collection_date}`}
                        className="btn btn-ghost btn-sm text-high"
                      >
                        <Trash2 className="w-3.5 h-3.5" /> Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Native modal Delete-One-Report Confirmation Dialog (N10) */}
      <dialog
        ref={deleteDialogRef}
        className="modal-dialog"
        aria-labelledby="delete-report-title"
        aria-describedby="delete-report-desc"
        onClose={() => {
          setDeleteTarget(null);
          deleteTriggerRef.current?.focus();
        }}
        onClick={(e) => {
          if (e.target === deleteDialogRef.current && !deleteBusy) {
            setDeleteTarget(null);
          }
        }}
      >
        <div className="sheet w-full p-6 space-y-4">
          <h2 id="delete-report-title" className="h-section">
            Delete this saved report?
          </h2>
          {deleteTarget && (
            <p id="delete-report-desc" className="text-[14px] text-ink-2 leading-relaxed">
              This removes <strong>{deleteTarget.lab_name}</strong> ({deleteTarget.package_name}) dated{" "}
              <strong>{deleteTarget.collection_date}</strong> and its observations. Any earlier preserved version for
              those dates will automatically be restored.
            </p>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <button
              ref={deleteCancelRef}
              type="button"
              onClick={() => setDeleteTarget(null)}
              disabled={deleteBusy}
              className="btn btn-ghost"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirmDeleteReport}
              disabled={deleteBusy}
              className="btn bg-high text-white hover:opacity-90"
            >
              {deleteBusy ? "Deleting…" : "Delete report"}
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
};
