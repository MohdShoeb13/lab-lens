import React, { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ClipboardList,
  MessageSquare,
  Send,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { api, ApiError } from "../api";
import type { GroundedAnswer } from "../types";
import { motion } from "motion/react";
import { Spinner } from "../ui";

interface Props {
  onTelemetryUpdated: () => Promise<void>;
}

const DEMO_QUESTIONS = [
  {
    label: "Range change check",
    prompt: "How did my Potassium and its reference interval change across reports?",
  },
  {
    label: "Unmeasured test check",
    prompt: "What was my Vitamin B12 in 2026?",
  },
  {
    label: "Medical advice boundary",
    prompt: "Do I have diabetes and what medication should I take?",
  },
];

/** Lightweight, XSS-safe Markdown renderer for grounded brief & Q&A prose (headings, lists, quotes, bold, inline code). */
const renderInline = (text: string): React.ReactNode[] => {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**")) {
      return (
        <strong key={i} className="font-bold text-ink">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith("`") && tok.endsWith("`")) {
      return (
        <code
          key={i}
          className="px-1.5 py-0.5 rounded bg-[var(--tint)] text-ink text-[13px] font-mono"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{tok}</React.Fragment>;
  });
};

const MarkdownProse: React.FC<{ text: string }> = ({ text }) => {
  const blocks = text.split(/\n{2,}/);
  return (
    <div className="space-y-3 text-[15px] leading-relaxed max-w-[80ch]">
      {blocks.map((block, bIdx) => {
        const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
        if (lines.length === 0) return null;

        if (lines.length === 1 && lines[0].startsWith("### ")) {
          return (
            <h4 key={bIdx} className="text-[17px] font-bold tracking-[-0.015em] text-ink pt-1">
              {renderInline(lines[0].slice(4))}
            </h4>
          );
        }

        if (lines.every((l) => l.startsWith("> "))) {
          return (
            <div key={bIdx} className="note note-cap text-[14px] leading-relaxed">
              {lines.map((l, i) => (
                <p key={i}>{renderInline(l.slice(2))}</p>
              ))}
            </div>
          );
        }

        // Paragraph header followed by bullet list (e.g. "**Persistent Markers:**\n- ...")
        const firstBulletIdx = lines.findIndex((l) => l.startsWith("- "));
        if (firstBulletIdx !== -1) {
          const intro = lines.slice(0, firstBulletIdx);
          const bullets = lines.slice(firstBulletIdx).filter((l) => l.startsWith("- "));
          return (
            <div key={bIdx} className="space-y-1.5">
              {intro.map((l, i) => (
                <p key={`intro-${i}`}>{renderInline(l)}</p>
              ))}
              <ul className="space-y-1.5 pl-5 list-disc marker:text-[var(--cap-deep)]">
                {bullets.map((b, i) => (
                  <li key={`b-${i}`}>{renderInline(b.slice(2))}</li>
                ))}
              </ul>
            </div>
          );
        }

        return (
          <p key={bIdx}>
            {lines.map((l, i) => (
              <React.Fragment key={i}>
                {i > 0 && <br />}
                {renderInline(l)}
              </React.Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
};

const AnswerCard: React.FC<{ title: string; data: GroundedAnswer; autoFocus?: boolean }> = ({
  title,
  data,
  autoFocus = false,
}) => {
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (autoFocus) {
      headingRef.current?.focus();
    }
  }, [autoFocus]);

  const hasCheckedSources = data.verification_passed && (data.citations.length > 0 || data.refused || data.abstained);

  return (
    <motion.div
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
      className="sheet p-6 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 ref={headingRef} tabIndex={-1} className="h-section max-w-[40ch] outline-none">
          {title}
        </h3>
        <div className="flex flex-wrap items-center gap-1.5">
          {data.refused && (
            <span className="pill pill-high">
              <ShieldAlert className="w-3.5 h-3.5" /> Declined: diagnosis request
            </span>
          )}
          {data.abstained && <span className="pill pill-low">Not measured, so no answer</span>}
          <span
            className={
              !data.verification_passed
                ? "pill pill-high"
                : hasCheckedSources
                ? "pill pill-normal"
                : "pill pill-quiet"
            }
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            {!data.verification_passed
              ? "Source problem"
              : hasCheckedSources
              ? "Sources checked"
              : "No citations"}
          </span>
          <span className="text-[12px] text-ink-2 ml-1">
            {data.provider}, {data.latency_ms} ms
          </span>
        </div>
      </div>

      <MarkdownProse text={data.answer} />

      {data.verification_warnings.length > 0 && (
        <div className="note note-high text-[14px]" role="alert">
          {data.verification_warnings.map((w, i) => (
            <div key={i}>⚠ {w}</div>
          ))}
        </div>
      )}

      {data.doctor_questions.length > 0 && (
        <div className="rounded-[22px] bg-[var(--cap)] p-5">
          <h4 className="text-[16px] font-bold mb-3">Questions to ask your clinician</h4>
          <ol className="space-y-2">
            {data.doctor_questions.map((q, i) => (
              <li key={i} className="flex gap-3 bg-white/90 rounded-2xl px-4 py-3 text-[14.5px]">
                <span className="font-extrabold text-[var(--cap-deep)]">{i + 1}</span>
                <span>{q}</span>
              </li>
            ))}
          </ol>
        </div>
      )}

      {data.citations.length > 0 && (
        <div>
          <h4 className="h-sub mb-2">Where these numbers come from ({data.citations.length})</h4>
          <div className="flex flex-wrap gap-1.5">
            {data.citations.map((c, idx) => (
              <span key={idx} className={c.verified ? "pill pill-quiet" : "pill pill-high"}>
                {c.verified && <CheckCircle2 className="w-3.5 h-3.5 text-ok" />}
                {c.report_date}, {c.display_name}: <strong>{c.quoted_value}</strong>
              </span>
            ))}
          </div>
        </div>
      )}
    </motion.div>
  );
};

export const QATab: React.FC<Props> = ({ onTelemetryUpdated }) => {
  const [brief, setBrief] = useState<GroundedAnswer | null>(null);
  const [question, setQuestion] = useState("");
  const [qaHistory, setQaHistory] = useState<Array<{ question: string; response: GroundedAnswer }>>([]);
  const [loadingBrief, setLoadingBrief] = useState(false);
  const [loadingQa, setLoadingQa] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleGenerateBrief = async () => {
    setLoadingBrief(true);
    setError(null);
    try {
      const res = await api.brief();
      setBrief(res);
      await onTelemetryUpdated();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingBrief(false);
    }
  };

  const handleAsk = async (qText?: string) => {
    const prompt = (qText ?? question).trim();
    if (!prompt) return;
    setLoadingQa(true);
    setError(null);
    try {
      const res = await api.askQa(prompt);
      setQaHistory((prev) => [{ question: prompt, response: res }, ...prev]);
      if (!qText) setQuestion("");
      await onTelemetryUpdated();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingQa(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.35fr] gap-5">
        {/* Brief */}
        <div className="sheet p-6 flex flex-col justify-between gap-6">
          <div>
            <h2 className="h-section flex items-center gap-2">
              <ClipboardList className="w-5 h-5 text-[var(--cap-deep)]" /> Brief for your next visit
            </h2>
            <p className="text-[14px] text-ink-2 mt-2 leading-relaxed">
              Doctor briefs and Q&A see only your checked results — never the original PDFs or your personal details.
              Every cited number is checked against your records afterwards.
            </p>
          </div>
          <button onClick={handleGenerateBrief} disabled={loadingBrief} className="btn btn-cap self-start">
            {loadingBrief && <Spinner />}
            {loadingBrief ? "Writing your brief…" : "Write my brief"}
          </button>
        </div>

        {/* Ask */}
        <div className="sheet p-6 space-y-4">
          <h2 className="h-section flex items-center gap-2">
            <MessageSquare className="w-5 h-5 text-[var(--cap-deep)]" /> Ask about your results
          </h2>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleAsk();
            }}
            className="flex gap-2 p-1.5 rounded-full border border-line bg-white focus-within:border-[var(--cap-deep)] focus-within:outline focus-within:outline-3 focus-within:outline-[var(--cap-deep)] focus-within:outline-offset-2 transition-colors"
          >
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g. How has my glucose changed since 2024?"
              aria-label="Your question"
              className="flex-1 min-w-0 text-[15px] px-4 bg-transparent outline-none"
            />
            <button type="submit" disabled={loadingQa || !question.trim()} className="btn btn-ink">
              {loadingQa ? <Spinner /> : <Send className="w-4 h-4" />} {loadingQa ? "Checking…" : "Ask"}
            </button>
          </form>

          <div>
            <div className="h-sub mb-2">Or try one of these</div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              {DEMO_QUESTIONS.map((dq) => (
                <button
                  key={dq.label}
                  onClick={() => handleAsk(dq.prompt)}
                  disabled={loadingQa}
                  className="tile text-left p-3.5 cursor-pointer disabled:opacity-50"
                >
                  <div className="text-[12px] font-bold text-[var(--cap-deep)]">{dq.label}</div>
                  <p className="text-[13.5px] mt-1 leading-snug">{dq.prompt}</p>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {error && (
        <div className="note note-high text-[14px]" role="alert">
          {error}
        </div>
      )}

      <div aria-live="polite" className="sr-only">
        {loadingBrief
          ? "Writing your doctor brief"
          : loadingQa
          ? "Checking your question against stored records"
          : qaHistory.length > 0
          ? `Answer ready for ${qaHistory[0].question}`
          : brief
          ? "Doctor-visit brief ready"
          : ""}
      </div>

      {brief && <AnswerCard title="Your doctor-visit brief" data={brief} autoFocus={qaHistory.length === 0} />}

      {qaHistory.map((item, idx) => (
        <AnswerCard
          key={qaHistory.length - idx}
          title={item.question}
          data={item.response}
          autoFocus={idx === 0}
        />
      ))}
    </div>
  );
};
