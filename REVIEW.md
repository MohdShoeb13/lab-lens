# LabLens Code Review

- **First pass:** commit `7c73ef5` (`feat(ui): clinical-glass restyle and 3D sample rack`), 2026-12-11. Findings B1–B10, S1–S5, R1–R2, A1–A9 and L1–L9 are below.
- **Second pass (re-review):** 2026-12-11, on the uncommitted working tree on `main` on top of `7c73ef5`. It found N1–N10; see [Second pass](#second-pass-are-the-fixes-real).
- **Third pass:** 2026-12-11, on the fixes for N1–N10 (22 more files changed, still uncommitted on `main`). See [Third pass](#third-pass-the-fixes-for-n1n10).
- **Fourth pass:** 2026-12-11. N11 and N12 are fixed. **I (the reviewer) wrote these two fixes**, at the owner's request, not the team. See [Fourth pass](#fourth-pass-n11-and-n12-fixed).
- **Status: signed off. No further review is needed.** No path left in this file can auto-approve a wrong clinical flag. One condition: the team should read the N11/N12 diff before merging, because the reviewer wrote it and so it has had no independent check. Everything else left is Low or optional.
- **Scope:** the whole repo. Backend (FastAPI, domain, LLM adapters, SQLite), frontend (React/TS), tests, evals and docs.
- **How:** I read all of the source and ran the tests and the build. I ran small probe scripts against the code and ran the app locally. See [How this review was done](#how-this-review-was-done) for what was and was not checked.

---

## Fourth pass: N11 and N12 fixed

**Signed off.** My bar for sign-off is that no path may auto-approve a wrong clinical flag. By that bar, nothing left in this file blocks sign-off.

**Who made the fix:** I did, at the owner's request, not the team. So this is not an independent check. Please have the team read the diff before merging:

- `backend/domain/verifier.py`: the test-name check (N11) and the range-unit check (N12).
- `backend/domain/intervals.py`: ranges and graded scales keep the unit they print.
- `backend/domain/registry.py`: a new `printed_names()` that lists every name a report may print.
- `tests/test_n11_n12_fixes.py`: 33 new tests. No existing test was changed.

**N11, the fix:** the line's test label must name the row's own test.

- The whole test name must appear as whole words. One shared word is no longer enough.
- A match does not count when a longer registered name for another test covers it ("HDL" inside "Non-HDL Cholesterol", "Hemoglobin" inside "Glycosylated Hemoglobin (HbA1c)"). It also does not count when the name is joined to the word before it by a hyphen ("Non-HDL").
- In a table, every word in the test cell must belong to a name for this test. In a line without `|` separators, no other word may sit between the name and the value.
- The check uses the row's assay. For an ambiguous name like "T3", that is the assay the human picked.

**N12, the fix:** a unit printed inside a range must match the result's unit.

- A different spelling of the same unit is fine: U/L and IU/L, or mmol/L and mEq/L.
- Any other unit gets the existing blocking `UNPARSED_REFERENCE_INTERVAL` issue, with a message that names both units. The reviewer must edit the range or clear it. So there is no schema or UI change.
- **The graded scales had the same hole,** and it is fixed too. Vitamin D 45.5 nmol/L is 18.2 ng/mL, which is deficient. Against bands printed in ng/mL, it was approved as `normal`. Bands printed in mixed units are now unparsed.
- **The unit is also read from the evidence line.** An LLM may copy "3.9 - 5.6" from a cell that prints "3.9 - 5.6 mmol/L". The range text still matches the line, so the first version of this fix scored it as mg/dL and approved it as `high`. Now the unit printed right after the range on the line counts too. Only units the registry knows count, so a flag such as "H" or trend values after the range are ignored. A reviewer who retypes "3.9 - 5.6" is still blocked, and one who types "70 - 100" can save.
- I chose to block, not convert. On one row, a range in another unit more likely means an extraction mix-up than a real report. Blocking also keeps every saved range in its row's own unit, so the range-change check in `engine.py` stays correct without a change.

**Probes now:**

```text
N11  LDL 36.0 from the HDL line                   -> needs review (EVIDENCE_NOT_FOUND)
N11  HDL 108 from the LDL line                    -> needs review (EVIDENCE_NOT_FOUND)
N11  Total 108 from the LDL line                  -> needs review (EVIDENCE_NOT_FOUND)
N11  HDL Cholesterol 141 from the Non-HDL line    -> needs review (EVIDENCE_NOT_FOUND)
N11  LDL and HDL swaps on lines without "|"       -> needs review (EVIDENCE_NOT_FOUND)
N12  Glucose 90 mg/dL, "3.9 - 5.6 mmol/L"         -> needs review (UNPARSED_REFERENCE_INTERVAL)
N12  Glucose 5.0 mmol/L, "70 - 100 mg/dL"         -> needs review (UNPARSED_REFERENCE_INTERVAL)
N12  Vit D 45.5 nmol/L, graded bands in ng/mL     -> needs review (UNPARSED_REFERENCE_INTERVAL)
N12  Glucose 90 mg/dL, range copied as "3.9 - 5.6"
     from a line printing "3.9 - 5.6 mmol/L"      -> needs review (UNPARSED_REFERENCE_INTERVAL)
N12  the same on a line without "|", and graded
     bands whose "ng/mL" was dropped              -> needs review (UNPARSED_REFERENCE_INTERVAL)
```

**Before the fix**, as measured: in the third pass, the three lipid swaps (with other values) and the swaps on lines without `|` were auto-approved, and so were both glucose cases. For the graded case, I ran the old scaling through the parser and evaluator: 45.5 nmol/L came out `normal`. I found the Non-HDL case while fixing N11 and did not run it on the old code. The dropped-unit cases were auto-approved by the first version of this fix (glucose as `high`, Vitamin D as `normal`) before I closed them.

**Controls that must stay approved, and do:** HDL from its own line; "LDL" from "Cholesterol - LDL"; HbA1c from "Glycosylated Hemoglobin (HbA1c)"; Hemoglobin from "Hemoglobin (Hb)"; a trend-column row; T3 after the human picks Total T3; Glucose 91 mg/dL against "70 - 100 mg/dL"; SGPT U/L against "Upto 40 IU/L"; Potassium mmol/L against "3.5 - 5.1 mEq/L"; and Vitamin D ng/mL against ng/mL bands. One old safe-side miss is also fixed: "Vitamin D" against `Vitamin D (25-OH) 45.5 …` is now read as 45.5 and approved, where before it went to review.

**What I checked:**

- **Tests:** `pytest`: **105 passed** (the 72 from before plus 33 new).
- **Demo fixtures:** all 87 rows of the three demo reports still auto-approve with their evidence verified. Load-all gives the same counts as in the third pass: 73 inserted and 14 preserved, then 73 skipped as duplicates on the second load. The ambiguous fixture still gives the same 3 review rows (`AMBIGUOUS_ASSAY`, `UNKNOWN_UNIT`, `UNMAPPED_ASSAY`).
- **Evals:** mock evals 12/12. I restored `evals/latest_report.md` afterwards.
- **Frontend:** not changed, so I did not re-run `tsc` or the build.

**Limits and trade-offs:**

- **Stricter on the safe side.** A table cell with extra words, such as "Hemoglobin (Photometry)", now goes to review. One approval saves it, because `EVIDENCE_NOT_FOUND` can be overridden by a human.
- **Lines without `|` are weaker than tables.** There, a word in front of the name can't be told apart from a category prefix ("CBC Hemoglobin"). So "Glycated Hemoglobin 5.2 %" passes the name check as Hemoglobin. In this example, the unit check stops it (% is not a Hemoglobin unit, and "g/dL" is not on that line). The demo PDFs and the mock use table rows.
- **Only a unit on the same line counts.** A range unit printed only in a column header ("Reference (mmol/L)") is not seen. That was true before this fix as well.
- **Rows saved before this fix are not re-checked.** If the real database has a row scored against a range in another unit, delete and re-import that report.

### Fourth-pass status

| ID | Third pass | Fourth pass | Evidence |
|---|---|---|---|
| N11 | Open (Medium) | **Fixed** (by the reviewer) | Probes above. `tests/test_n11_n12_fixes.py` has 7 swap cases, 3 evidence cases and 7 controls. |
| N12 | Open (Medium) | **Fixed** (by the reviewer) | Probes above, including graded scales and units dropped from the extracted range. 6 blocked cases, 9 controls, the graded-unit parser, and two edit/clear flows. |
| B2 | Partial | **Fixed** | With N1 and N11 fixed, the evidence must be one source line whose label names the row's own test, with the value in its result position. |

Of the 38 original items: **29 fixed, 7 partly fixed, 2 open.** None of the partial or open items can auto-approve a wrong flag.

---

## Third pass: the fixes for N1–N10

*Third-pass text, kept for the record. N11 and N12 were fixed in the [fourth pass](#fourth-pass-n11-and-n12-fixed).*

**Not signed off yet.** Two Medium issues, N11 and N12, still let a wrong clinical flag be saved with no human review. Fix those two and the review is done from my side.

My bar for sign-off: **no path may auto-approve a wrong clinical flag.** By that bar, nothing else left in this file blocks sign-off. That includes N13–N15, S5, R2, the L items, the tooling, and the small leftovers.

**Result:**

- **All 10 second-pass findings are fixed** (N1–N10).
- **Three more original items are now fixed:** B10, S2 and Observability. Of the 38 original items:
  - 28 are fixed;
  - 8 are partly fixed;
  - 2 are open.
- **New this round:** 2 Medium issues (N11, N12), 3 Low ones (N13–N15), and a short list of small leftovers.
- **One over-claim:** the new test file says S5 is fixed. Committed stages now drop their text, but uncommitted stages keep it, and the README still has no note on plain-SQLite storage. S5 stays Partial.

**What I checked:**

- **Tests:** `pytest`: **72 passed**. That is 11 original tests, 23 from my B1/B4 fix, 28 from the team's second round, and 10 new ones in `tests/test_rereview_fixes.py`.
- **Build:** `tsc -b` and `vite build` pass. Bundle sizes are unchanged: the main chunk is 325 kB (108 kB gzipped), and the 3D chunk is still 859 kB.
- **Evals:** mock evals 12/12. I restored the tracked `evals/latest_report.md` afterwards.
- **One existing test changed, fairly.** The B7 test now uses ranges that really can't be parsed ("See lab footnote", "Varies by trimester", "10 / 20 / 30"). Its old examples parse by design after the N2 fix, and `test_rereview_fixes.py` tests them. The test is not weaker.
- **Probes:** I re-ran every N1–N10 probe, plus the new edge cases quoted below, with throwaway databases and the mock provider.
- **The app:** I ran it with the mock provider, a throwaway database and port 5173. I checked both dialogs by keyboard, deleting a report, the chart tooltip, the scale cue, and 375 px.

### Third-pass status

| ID | Team's claim | Result | Evidence |
|---|---|---|---|
| N1 | Fixed | **Fixed** | Two-line snippet, range bound and dropped range all go to review now. The correct row is still approved. |
| N2 | Fixed | **Fixed** | "13.0 - 17.0 g/dL", "Up to 40", "Upto 40 U/L" and "<5.7 %" now parse. An unparsed range can be edited ("0 - 40" saves as `normal`) or cleared ("" saves as `unscored`), and the review row has a range field. The unit part brought a new issue: [N12](#n12-a-unit-printed-inside-the-range-is-ignored-medium). |
| N3 | Fixed | **Fixed** | A native `<dialog>` with `showModal()`. Focus starts on Cancel, Tab stays inside, Escape closes it, and focus returns to Reset. |
| N4 | Fixed | **Fixed** | The tooltip reads "Report reference range : 3.5 – 5.1". |
| N5 | Fixed | **Fixed** | The cue now has its own line (y 418–435), below the bound labels (y 400–417). |
| N6 | Fixed | **Fixed** | Prose numbers are checked only against tests that are cited or named, so "Hemoglobin was 4.2" now fails. It still passes if the answer also names Potassium. That is a limit of the method, not a bug. |
| N7 | Fixed | **Fixed** | `GET /api/brief` → 405, and `POST /api/brief` from another site → 403. Allowed origins come from `LABLENS_ALLOWED_ORIGINS`, and Vite has `strictPort: true`. |
| N8 | Fixed | **Fixed** | Both OpenRouter calls catch `httpx.TransportError` ([providers.py:455](backend/llm/providers.py#L455), [:466](backend/llm/providers.py#L466)). |
| N9 | Fixed | **Fixed** | The brief says "latest full panel (2026-07-30)", and the card says "Latest 2+ reports". A second load-all reports "73 already up to date" separately. Error titles now depend on the error code. |
| N10 | Fixed | **Fixed** | A Saved reports list, with a Delete button and a confirm dialog for each report. Deleting the 2025-07-10 trend report removed its 15 results. Three Low issues: [N13](#n13-the-delete-dialog-promises-a-restore-that-does-not-happen-low), [N14](#n14-focus-is-lost-after-deleting-a-report-low), [N15](#n15-delete-buttons-are-off-screen-on-a-phone-low). |
| B2 | — | **Partial** | N1 is fixed, but a row from another test that shares a word still passes: [N11](#n11-a-row-from-another-test-that-shares-a-word-still-passes-medium). |
| B10 | Fixed | **Fixed** | The three first-pass questions are now refused, and "What does 'diagnostic' mean…" is not. Unmapped and ambiguous rows are `unscored` before review. Small leftovers below. |
| S2 | — | **Fixed** | N7 is fixed. No per-launch token was added, and none is needed. The custom header forces a browser preflight, and a DNS-rebinding page's Origin is not on the list, so its writes get 403. (Reads are a separate small leftover below.) |
| S5 | Fixed | **Partial** | Committed stages drop their redacted text. Uncommitted stages keep it (886 characters in the probe), and the README has no note on plain-SQLite storage. |
| Obs. | Fixed | **Fixed** | Telemetry now has separate `review_flags_count` and `citation_warnings_count`. |
| R2 | — | **Partial** | N8 is fixed. The default model IDs are unchanged, and there is no startup check. |
| Arch., L1–L3, L5, L7, Tooling | — | **Unchanged** | Not part of this round. In L7, the Q&A jargon and `pdfplumber` are gone, but the Damco footer remains. |

### New findings (third pass)

#### N11. A row from another test that shares a word still passes (Medium)

> **Fourth pass: Fixed** by the reviewer. The label must name the row's own test, by whole words and through the registry. See [Fourth pass](#fourth-pass-n11-and-n12-fixed). The line numbers below are from the third-pass code.

The test-name check accepts the snippet if it contains *any one* word of the test name ([verifier.py:106](backend/domain/verifier.py#L106)). The result is then read from the cell after the best-matching name cell ([:109](backend/domain/verifier.py#L109), [:147](backend/domain/verifier.py#L147)). So "LDL Cholesterol" matches the HDL line on the word "cholesterol".

Probe, on a lipid panel with HDL 45, LDL 130 and Total 210:

```text
LDL = 45,   snippet = the HDL line          -> approved, LDL 45, normal
HDL = 130,  snippet = the LDL line          -> approved, HDL 130, high
Total = 130, snippet = the LDL line         -> approved, Total 130, high
LDL = 130,  snippet = the LDL line (control) -> approved, LDL 130, high
```

- The same thing happens with a line that has no `|` separators.
- Any pair of tests that share a word is at risk: Free/Total T3 and T4, Vitamin D and B12, Bilirubin Total and Direct.
- **This is not new code.** The any-word check was already there at the second pass, and that pass never tried two tests that share a word. So it counts against B2, which stays Partial.

**Fix:**
- Resolve the snippet's test cell through the registry, and require the same canonical code as the row: `reg.resolve(cell) == assay`.
- Or require the full test name or one of its aliases, not just one word.
- Matching on aliases also fixes a safe-side miss: "Vitamin D" against `Vitamin D (25-OH) 45.5 …` goes to review today, because the "25" in the name is read as the result.

#### N12. A unit printed inside the range is ignored (Medium)

> **Fourth pass: Fixed** by the reviewer. The range's unit must match the result's unit (or convert with the same factor); otherwise the range is blocked as unparsed. Graded scales had the same hole and are fixed too. See [Fourth pass](#fourth-pass-n11-and-n12-fixed).

The N2 fix accepts a unit after a range (`_UNIT_SUFFIX`, [intervals.py:45](backend/domain/intervals.py#L45)), but it never compares that unit with the row's unit. The bounds are then scaled with the row's own conversion factor, as if they were in the row's unit.

```text
Glucose 90 mg/dL,   range "3.9 - 5.6 mmol/L" -> approved, high    (90 mg/dL is about 5.0 mmol/L: normal)
Glucose 5.0 mmol/L, range "70 - 100 mg/dL"   -> approved, low     (bounds scaled to 1261–1802 mg/dL)
Glucose 90 mg/dL,   range "70 - 100 mg/dL"   -> approved, normal  (control)
```

- **Before this round,** these ranges were "unparsed" and went to review. **Now** they are auto-approved with a wrong flag.
- **When it happens:** labs that print SI and conventional units side by side can produce this.
- **Where it came from:** the second pass's own N2 suggestion said to "parse ranges that end in a unit", and did not say to check that unit.

**Fix:** if the range carries a unit, convert it with the registry (`convert_unit`) or require it to match `raw_unit`. Otherwise, treat the range as unparsed.

#### N13. The delete dialog promises a restore that does not happen (Low)

The dialog says "Any earlier preserved version for those dates will automatically be restored" ([IngestTab.tsx:793](frontend/src/components/IngestTab.tsx#L793)).

- **Same-day re-import of a full report:** the promise holds.
- **Trend-column rows:** it does not hold. A trend row that loses to a full report is only counted, never stored ([repository.py:343](backend/storage/repository.py#L343)).

In the probe, deleting the Oct 2024 full report removed its 20 results. The Oct 2024 Hemoglobin point disappeared, even though the 2026 trend column restates it.

**Fix:** store losing trend rows as lower-rank history, so the restore really happens. Or reword the dialog.

#### N14. Focus is lost after deleting a report (Low)

After "Delete report", focus goes to `<body>`. The dialog returns focus to the button that opened it, but that button was in the deleted row (WCAG 2.4.3). The success notice is announced, which helps.

**Fix:** after a successful delete, move focus to the "Saved reports" heading or to the notice.

#### N15. Delete buttons are off-screen on a phone (Low)

At 375 px, the Saved reports table is 447 px wide inside a 328 px box. Every Delete button starts at x = 361, so the user has to scroll the table sideways to find it.

**Fix:** stack the columns on small screens, or put the action first.

#### Small leftovers (Low, optional)

- **A row whose range was dropped cannot be saved as unscored from the UI.** The placeholder says "or blank for unscored", but Approve stays off while the field is blank ([IngestTab.tsx:260](frontend/src/components/IngestTab.tsx#L260)). Typing the printed range works.
- **The Approve button's hint is incomplete.** It says "Resolve the blocking test or unit issue" and does not mention the range ([IngestTab.tsx:683](frontend/src/components/IngestTab.tsx#L683)).
- **Refusal gaps and README wording.** "Am I pre-diabetic?" (with a hyphen) and "Is this cancer?" are not refused. README line 40 still calls the regex a "deterministic non-diagnostic refusal guardrail". It is a first-layer keyword list, as the code comment now says.
- **The tooltip shows the range three times:** "Report reference range", "Report ref max" and "Report ref min".
- **`ALLOWED_ORIGINS` is dead code.** The constant at [main.py:36](backend/main.py#L36) is unused; the list now comes from config.
- **No Host header check.** A DNS-rebinding page can read lab results through the GET routes. Add `TrustedHostMiddleware` for `localhost` and `127.0.0.1`.

---

## Second pass: are the fixes real?

*The figures in this section are from the second pass. For the current status, see [Third pass](#third-pass-the-fixes-for-n1n10).*

**Mostly, yes.** The critical and high findings were fixed with real code and real tests, not just copy changes. I re-ran every first-pass probe against the new code:

- 25 of 38 items are **fixed**;
- 11 are **partly fixed**;
- 2 are still **open**.

The fixes also brought 3 new Medium issues and 7 Low ones ([N1–N10](#new-findings-second-pass)).

I graded each item against the fix its first-pass text asked for. A problem that only exists in the new code is listed as a new finding, not counted against the old one.

The fix-status note added to this file said every item in its list was fixed. The probes disagree on **B2**, on **S2**, and on one B10 sub-item:
- **B2:** a two-line snippet still breaks the "same line" rule.
- **S2:** a costly endpoint is still unguarded.
- **B10:** rows with an unmapped test are still scored.

**Who fixed what:** I fixed B1 and B4 myself in the step before this round, with `tests/test_review_queue.py` and `tests/test_graded_bands.py` (23 tests). They are re-checked here, but that is not an independent check. Everything else was the team's work.

**What the fixes did well:**

- The evidence check now ties value, unit and range to a snippet that must exist in the PDF. Per-test plausibility ranges catch unit mix-ups.
- Commits are idempotent. History is kept instead of overwritten, and old databases migrate without losing rows.
- The accessibility work is thorough: labels, row context, live regions, a real tabs pattern, chart shapes, and focus on new answers.
- There are now 62 tests, up from 11 (28 from the team, 23 from my B1/B4 fix), including an end-to-end golden test after "Load all 3 reports".

**How I checked this round:**

- **Tests and build:** `pytest`: 62 passed. `tsc -b` and `vite build` pass. Mock evals: 12/12. I restored the tracked `evals/latest_report.md` afterwards.
- **Probes:** I re-ran every first-pass probe, plus new edge cases. They call the real functions and the API through `TestClient`, with throwaway databases and the mock provider.
- **Migration:** I built an old-format database with the first-pass code, then opened it with the new code. All 73 results and 5 reports came through unchanged.
- **The app:** I ran it with the mock provider, a throwaway database and port 5173, at 1440×900 and 375×812. I checked the review flow, the Reset dialog by keyboard, the tabs, drag-and-drop, the Trends chart and Q&A focus.
- **Not done:** screen reader, axe, any live LLM provider, load testing.

### Status of every finding (second pass)

| ID | Team's claim | Result | Evidence |
|---|---|---|---|
| B1 | Fixed (my fix) | **Fixed** | An untouched low-confidence row: inserted 0, skipped 1. In the app, only changed rows are sent. |
| B2 | Fixed | **Partial** | A swapped value, an invented range and a wrong unit now go to review. A two-line evidence snippet still gets a swapped value auto-approved: [N1](#n1-two-line-evidence-snippets-get-past-the-evidence-check-medium). |
| B3 | Fixed | **Fixed** | An empty quote, `'1'`, an invented prose number, and numbers with no citations all fail now. A number taken from a different test still passes: new finding [N6](#n6-prose-numbers-are-checked-against-the-whole-record-not-the-test-low). |
| B4 | Fixed (my fix) | **Fixed** | 20 label and boundary tests. The first-pass probe now gives the right flags. |
| B5 | Fixed | **Fixed** | Jan 2024 Vitamin D reads the full range and scores `normal`. "3 false flags prevented" is now correct: each of the three is a real flip. |
| B6 | Fixed | **Fixed** | The server returns 422 and names the row. In the app, "Save 3 approved results" saved 3. |
| B7 | Fixed | **Fixed** | Unparsed ranges get an honest, blocking issue. But those rows now cannot be saved at all: [N2](#n2-rows-with-an-unparsed-range-can-never-be-saved-medium). |
| B8 | Fixed | **Fixed** | After the one-test printout, "not in latest" stays at 8 of 25 (it was 24 of 25). History is kept, and old databases migrate intact. |
| B9 | Fixed | **Fixed** | A re-commit returns 409. A second "Load all 3 reports" changes nothing. The API can delete one report, but there is no button for it: [N10](#n10-delete-one-report-has-no-button-low). |
| B10 | Fixed (4 sub-items) | **Partial** | The four listed sub-items are done. The refusal regex is unchanged, and unmapped rows are still scored before review. |
| Arch. | 1–4 and 7 open | **Partial** | Item 5 is fixed and item 6 is better. Items 1–4 and 7 are open, as the team says. |
| S1 | Fixed | **Fixed** | The key is not in the URL or any log line. |
| S2 | Fixed | **Partial** | Cross-origin writes get 403. But `GET /api/brief` still runs the LLM from any site, and a Vite port change breaks saves: [N7](#n7-two-gaps-in-the-cross-origin-guard-low). |
| S3 | Fixed | **Fixed** | No file names in telemetry or the Q&A prompt. Raw names are still kept in two local tables (Low). |
| S4 | Fixed | **Fixed** | The probe line: 6 of 6 fields redacted, and result lines are untouched. A name with no label still passes. |
| S5 | Partly (2 of 3) | **Partial** | The chunked size check and clean error text are done. The data-retention note is not. |
| R1 | Fixed | **Fixed** | The upload runs in a thread pool. A 1 s deadline stopped five slow 429s after 1.2 s. |
| R2 | Fixed (listed items) | **Partial** | The listed items are done. The default model IDs are unchanged, and a connect error escapes unwrapped: [N8](#n8-an-openrouter-connect-error-escapes-unwrapped-low). |
| Obs. | Fixed | **Partial** | Latency, JSON logs and the double count are fixed. `warnings_count` still mixes two meanings. |
| A1 | Fixed | **Fixed** | The select and the input have labels that name the test. |
| A2 | Fixed | **Fixed** | "Approve T3" and "Skip T3", in a group named "Decision for T3". |
| A3 | Fixed | **Fixed** | Status and alert regions are in place, and a new answer takes focus. |
| A4 | Fixed | **Fixed** | The tabs pattern, with arrow keys and `#hash` URLs. Back works. |
| A5 | Fixed | **Fixed** | ▲ ▼ ◆ ● ◌ markers, a full legend, and a chart summary. |
| A6 | Fixed | **Fixed** | The confirm dialog says what will be deleted, which meets WCAG 3.3.4. The dialog does not manage focus: new finding [N3](#n3-the-reset-dialog-does-not-manage-focus-medium). |
| A7 | Fixed | **Fixed** | "Show full source line" and "Show detail" toggles. |
| A8 | Fixed | **Fixed** | Text fields get the 3 px focus outline. |
| A9 | Fixed | **Fixed** | All items, except the optional skip link. |
| L1 | Recharts split | **Partial** | The main bundle went from 760 kB to 320 kB. The 3D rack is still the hero, and its 859 kB chunk still loads first. |
| L2 | Tilt only | **Partial** | Data cards no longer tilt. The headline still animates word by word. |
| L3 | — | **Open** | Not part of this round. |
| L4 | Fixed | **Fixed** | Time axis, stepped band, hollow censored markers, and a Y unit. There is a new tooltip bug: [N4](#n4-chart-tooltip-shows-the-range-as-one-number-low). |
| L5 | KPI and range dot | **Partial** | Amber still means both low and borderline; red still means both high and abnormal. |
| L6 | Fixed | **Fixed** | A beyond-range cue was added, but it overlaps a label: [N5](#n5-above-scale-overlaps-the-bound-label-low). |
| L7 | — | **Partial** | The telemetry times now say UTC. The engineering terms remain. |
| L8 | Fixed | **Fixed** | A dropped file is uploaded. |
| L9 | Fixed | **Fixed** | All five points are fixed. The error title is still generic (Low). |
| Tooling | Open | **Open** | No linter, type checker, CI or lock file. |

### New findings (second pass)

#### N1. Two-line evidence snippets get past the evidence check (Medium)

> **Third pass: Fixed.** The snippet must be one line inside one source line, the value must be in the result cell (or the first number after the name), and a dropped range is blocking. All three probes below now go to review. A related gap remains: [N11](#n11-a-row-from-another-test-that-shares-a-word-still-passes-medium).

`_compact` turns line breaks into spaces ([verifier.py:34](backend/domain/verifier.py#L34)). So a snippet that covers two rows still counts as "found in the source" ([:131](backend/domain/verifier.py#L131)), and every field is then looked for in the joined text.

Probe, with `Hemoglobin | 15.4 | g/dL | 13.0 - 17.0` followed by `Potassium | 4.1 | mmol/L | 3.5 - 5.1` as the source:

```text
Hb = 4.1, snippet = Hb line + "Potassium | 4.1"   -> ('approved', 4.1, 'low', [])
Hb = 13.0 (the range's low bound), Hb line        -> ('approved', 13.0, 'normal', [])
Hb = 15.4, LLM leaves out the printed range       -> ('approved', 15.4, 'unscored', ['MISSING_REFERENCE_INTERVAL'])
```

- **The first case** auto-approves a swapped value as a clinical "low". 4.1 g/dL is inside Hemoglobin's plausibility range, so that check does not help.
- **The second case** passes because the value only has to be *some* number in the snippet.
- **The third case** passes because a printed range that the LLM drops is only a warning, so the row is saved unscored.

The team's `test_b2_swapped_value_across_lines_is_rejected` uses a one-line Hemoglobin snippet without 4.1, so it does not cover the first case.

**Fix:**
- Match the snippet inside a single source line (or table row), and reject snippets that contain a line break.
- Check that the value is the first number after the test name.
- Raise a blocking issue when the snippet holds a range but `raw_ref_interval` is empty.

#### N2. Rows with an unparsed range can never be saved (Medium)

> **Third pass: Fixed.** The common formats parse. The review row has a range field, and a human can edit or clear the range. The unit part brought a new issue: [N12](#n12-a-unit-printed-inside-the-range-is-ignored-medium).

B7 made an unparsed range a blocking issue, as the first pass suggested. But nothing lets a human clear it:

- **The backend** keeps the row in `needs_review` even after an explicit Approve. `UNPARSED_REFERENCE_INTERVAL` is not in the list of issues a human can override ([verifier.py:409](backend/domain/verifier.py#L409)).
- **The UI** disables Approve for these rows ([IngestTab.tsx:201](frontend/src/components/IngestTab.tsx#L201)).
- **The review row** has no field to edit the range. The frontend `RowOverride` type has no `raw_ref_interval`, although the backend accepts one.

```text
'13.0 - 17.0 g/dL'  kind=unparsed  after human Approve -> needs_review
'Up to 40'          kind=unparsed  after human Approve -> needs_review
'<5.7 %'            kind=unparsed  after human Approve -> needs_review
'0 - 40'            kind=range     after human Approve -> approved
```

These are common formats: ALT is often printed as "Up to 40", HbA1c as "<5.7 %", and many labs repeat the unit inside the range. Before the fix, such rows were saved as unscored with a wrong message. Now the only option is Skip, so real results are lost. The gap was in the first pass's own suggestion.

**Fix:**
- Parse `Up to X` / `Upto X`, and ranges that end in a unit or `%`.
- Add a "Correct range" field to the review row. The backend already re-checks `raw_ref_interval` overrides.
- Or allow "save as unscored" as an explicit human choice.

#### N3. The Reset dialog does not manage focus (Medium)

> **Third pass: Fixed.** It is a native `<dialog>` with `showModal()`. Checked by keyboard in the app: focus starts on Cancel, Tab stays inside, Escape closes it, and focus returns to Reset.

The new dialog has `role="dialog"` and `aria-modal="true"` ([App.tsx:640](frontend/src/App.tsx#L640)). But when I opened it from the keyboard in the app:

- focus stayed on the Reset button behind the dialog;
- Tab moved focus into the page behind it ("Prepare for a visit", then the rack buttons);
- Escape did not close it;
- after Cancel, focus went to `<body>`, not back to Reset.

A keyboard or screen-reader user can miss the dialog, or act on the page behind it. (WCAG 2.4.3 Focus Order, and the ARIA modal dialog pattern.)

**Fix:** use a native `<dialog>` with `showModal()`. It gives Escape, the focus trap and an inert background for free. Put first focus on Cancel, and return focus to Reset on close.

#### N4. Chart tooltip shows the range as one number (Low)

> **Third pass: Fixed.** The tooltip reads "3.5 – 5.1".

Hovering a point shows `Report reference range : 2040` for a 20–40 range (and `3.55.5` for 3.5–5.5). The new tooltip `formatter` ([TrendsTab.tsx:416](frontend/src/components/TrendsTab.tsx#L416)) passes the band's `[low, high]` array through as-is, which skips recharts' own `low ~ high` formatting.

**Fix:** return ``Array.isArray(val) ? `${val[0]} – ${val[1]}` : val``.

#### N5. "above scale" overlaps the bound label (Low)

> **Third pass: Fixed.** The cue now has its own line.

The L6 cue sits at the right edge of the same 16 px row as the bound labels ([ui.tsx:111](frontend/src/ui.tsx#L111)). On the Overview tiles, "above scale ›" (x 835–900) sits on top of "40" (x 865–879), so the two overlap and neither reads cleanly.

**Fix:** put the cue on its own line, or show it in place of the end label.

#### N6. Prose numbers are checked against the whole record, not the test (Low)

> **Third pass: Fixed.** Prose numbers are checked only against tests that are cited or named in the answer.

The prose check pools every number in the record ([qa_service.py:144](backend/analytics/qa_service.py#L144)) and accepts any prose number within 0.05 of one of them.

- An answer that says "Hemoglobin was 4.2" passed, because Potassium was 4.2.
- Small whole numbers nearly always match some count.

**Fix:** match each prose number against the values of the test it is about, or require it to equal one of the answer's verified citations.

#### N7. Two gaps in the cross-origin guard (Low)

> **Third pass: Fixed.** The brief is a guarded POST, allowed origins come from config, and Vite has `strictPort: true`.

- **A costly GET is not guarded.** `GET /api/brief` ([main.py:265](backend/main.py#L265)) calls the LLM and writes telemetry. From `Origin: http://evil.example` it returned 200, and telemetry went from 6 to 7 events. The page cannot read the reply, but with a paid provider it still spends tokens.
- **The allow-list is tied to fixed ports** ([main.py:36](backend/main.py#L36)), and the Vite config does not set `strictPort`. If port 5173 is busy, Vite moves to 5174, and every save, upload and reset returns 403. (Probe: 403 from `http://localhost:5174`, even with the header.)

**Fix:** make the brief a POST, so the guard covers it. Set `server.strictPort: true`, or read the allowed origins from config.

#### N8. An OpenRouter connect error escapes unwrapped (Low)

> **Third pass: Fixed.** The OpenRouter calls catch `httpx.TransportError`.

The OpenRouter loop catches only `httpx.TimeoutException` ([providers.py:455](backend/llm/providers.py#L455)). A `ConnectError` (no network, DNS failure) escapes as a raw httpx exception. The upload route then returns a bare 500 instead of the usual `{code, message}`.

**Fix:** catch `httpx.TransportError` there, as `_post_with_retry` already does for the other providers.

#### N9. Some copy no longer matches the logic (Low)

> **Third pass: Fixed.** All four points are fixed. Duplicates now have their own counter (`observations_duplicates_skipped`).

- **The mock brief names the wrong "latest package".** It says a test is "not included in latest package (2026-09-15)" ([mock_provider.py:389](backend/llm/mock_provider.py#L389)). But the not-in-latest rule now uses the latest full panel, 2026-07-30. The mock is the default provider, so users see this after any small printout.
- **The Overview card label is out of date.** It says "Out of range 2+ times" ([App.tsx:517](frontend/src/App.tsx#L517)), but "persistent" now means the latest two or more results in a row.
- **Re-loading the samples gives a wrong message.** It would say "87 full-report rows protected from trend-column overwrite" (added up from the API summary) ([IngestTab.tsx:132](frontend/src/components/IngestTab.tsx#L132)). They are exact duplicates; the same counter now counts both cases ([repository.py:353](backend/storage/repository.py#L353)). Add a separate duplicates count.

#### N10. Delete-one-report has no button (Low)

> **Third pass: Fixed,** with a Saved reports list and a confirm dialog. Three Low issues: N13–N15.

`DELETE /api/reports/{id}` works, and `api.deleteReport` exists ([api.ts:79](frontend/src/api.ts#L79)), but no screen calls it. Users still have only Reset to undo a bad import.

**Fix:** add a delete action to the report list, with a confirm.

---

## First-pass verdict (commit `7c73ef5`)

The design idea is strong, and most of the code follows it. LLM work is kept apart from deterministic code. Reference ranges are stored per report. Trend columns cannot overwrite full reports. PDFs fail closed. The UI is polished and clearly built with care.

But several of the safety promises in the README do not hold in the code. The deterministic layer has a few real holes, and the worst of them misreads clinical results:

1. **"Insufficient" Vitamin D is scored as normal.** The graded-band classifier matches `"sufficient"` inside `"insufficient"`.
2. **The review queue can be skipped.** A row the LLM marked as low confidence is saved without review, because the UI sends every row back as an "override".
3. **The value-in-PDF check is too weak.** The value only has to appear *somewhere* in the document. The LLM's unit and reference range are never checked, so a wrong unit is auto-approved as a 1982 mg/dL glucose.
4. **The citation checker accepts empty and partial quotes.** It never looks at numbers in the answer text.
5. **The demo's own headline cases are off.** Jan 2024 Vitamin D ends up "unscored" because of a clipped table cell, and that bug is then counted as a "false flag prevented".

Fix these five first. The rest is ordinary hardening.

---

## What works well

- **Clear split between LLM and deterministic code.** The LLM extracts rows and writes prose. Code does the units, ranges, merges and checks. The ARCHITECTURE.md table matches the module layout.
- **Assay registry is data, not code** ([assay_registry.json](backend/domain/assay_registry.json)). Ambiguous names (`T3`, `T4`, `Cholesterol`) are routed to a human instead of being guessed.
- **Reference ranges are stored per report** on each observation row. The drift audit compares them across reports.
- **Provenance-aware merge** ([repository.py:262-269](backend/storage/repository.py#L262)). A trend-column restatement cannot overwrite a full report.
- **Fail-closed PDF reading.** Scanned and corrupt PDFs get a 422 before any LLM call.
- **Human edits are re-verified** against the stored redacted text before commit.
- **Zero-key mock provider**, with 11 fast tests and a 12-case eval harness.
- **Safe errors and inputs in places that matter.** Errors use one shape, `{code, message}`. The fixture route has a path-traversal guard. Markdown is rendered without `dangerouslySetInnerHTML`, so there is no XSS path.
- **Frontend accessibility basics are in place:**
  - Flag chips use an icon as well as colour.
  - A global `:focus-visible` ring is set.
  - Reduced motion is respected (`MotionConfig reducedMotion="user"`, `useReducedMotion`).
  - The 3D canvas is `aria-hidden` and has keyboard date buttons plus an `aria-live` summary.
  - Icon buttons have labels, and there are proper `header` / `main` / `footer` landmarks with one `h1`.
- **Clean layout and code.** No sideways scroll at 375 px, `tsc --strict` passes, and the code is consistent and readable.

---

## Claims vs. behaviour

| Claim (README / UI copy) | What actually happened (first pass) | After the fixes | Section |
|---|---|---|---|
| "Verbatim Value-in-PDF Check (catches hallucinated numbers)" | The value may appear anywhere in the PDF. Unit and range are never checked. | Value, unit and range must sit in a snippet found in the PDF. A two-line snippet still gets through ([N1](#n1-two-line-evidence-snippets-get-past-the-evidence-check-medium)). *Third pass:* N1 is fixed, but a row from another test that shares a word still passes ([N11](#n11-a-row-from-another-test-that-shares-a-word-still-passes-medium)). *Fourth pass:* holds; N11 is fixed. | [B2](#b2-the-evidence-check-is-not-tied-to-the-row-high) |
| "An LLM must never invent clinical cutoffs" | The LLM's `raw_ref_interval` is used as-is to score the result. | Holds: the range must appear in the evidence snippet. *Third pass:* a range printed in another unit is scaled wrongly ([N12](#n12-a-unit-printed-inside-the-range-is-ignored-medium)). *Fourth pass:* holds; such a range is no longer scored. | [B2](#b2-the-evidence-check-is-not-tied-to-the-row-high) |
| "Clean verified rows pre-approved; flagged rows surfaced" | Low-confidence rows are saved without a human acting on them. | Holds. | [B1](#b1-low-confidence-rows-skip-the-review-queue-critical) |
| "Post-gen check that every cited value exists in SQLite" | Empty or partial quotes pass. Numbers in the prose are not checked. | Holds. Exact matches only, and prose numbers are checked, though against the whole record ([N6](#n6-prose-numbers-are-checked-against-the-whole-record-not-the-test-low)). | [B3](#b3-citation-check-is-loose-high) |
| QA tab: "Every number it quotes is checked against your records" | Same as above. "Sources checked" also shows when there are no citations at all. | Holds. The copy now says "every cited number", and an answer with no citations shows "No citations". | [B3](#b3-citation-check-is-loose-high) |
| Telemetry tab: "Never names … are stored" | The upload filename is stored and also sent to the cloud LLM in Q&A. | Holds for telemetry and the LLM. | [S3](#s3-filenames-leak-into-telemetry-and-the-llm-prompt-medium) |
| Fixture list: "graded Vit D" (Jan 2024) | With the default mock, Vitamin D 45.5 is stored as `unscored`. | Holds: scored `normal` against the full graded range. | [B5](#b5-the-demos-graded-vitamin-d-is-unscored-and-inflates-the-kpi-high) |
| Overview: "3 false flags prevented" | One of the three is "unscored vs normal", caused by the bug above. | Holds: still 3, and all three are now real flips. | [B5](#b5-the-demos-graded-vitamin-d-is-unscored-and-inflates-the-kpi-high) |
| Trends: "Not scored, because no range was printed" | Also shown for clipped, unparsed and out-of-band ranges. | Fixed: each row shows its own reason. | [B7](#b7-a-printed-but-unparsed-range-is-reported-as-not-printed-medium) |
| Trends: "The band steps when a lab revises its range" | The band slopes in a straight line between reports. | Holds. | [L4](#l4-chart-reads-time-and-ranges-wrongly) |
| Ingest error box: "No AI tokens were spent on it" | Shown for LLM errors (tokens were spent) and for commit errors. | Fixed: shown only for PDF-reading errors. | [L9](#l9-error-and-status-copy-is-sometimes-wrong) |
| Ingest: "Save 2 approved results" | The server saved 1 and silently skipped the other. | Holds: the count matches, and the server names any row it refuses. | [B6](#b6-approve-does-not-always-mean-saved-medium) |

---

## Backend

Severity: **Critical** = can mis-state a clinical result. **High** = breaks a stated invariant or leaks a secret. **Medium** = wrong output or fragile design. **Low** = polish.

### Correctness of clinical logic

#### B1. Low-confidence rows skip the review queue (Critical)

> **Fixed** by the reviewer, before the team's round. Re-checked in the re-review, but this is not an independent check.
> - The UI now sends only the rows the user changed (`IngestTab.tsx`, `handleCommit`).
> - `apply_human_override` leaves a `needs_review` override untouched, so it is never saved. Only an explicit `approved` sets `confidence=1.0`.
> - Covered by `tests/test_review_queue.py`. In the browser, the save request held only the two rows I changed; the untouched flagged row was neither sent nor saved.

- **The UI** sends every staged row as an override, including rows the user never touched ([IngestTab.tsx:43-54](frontend/src/components/IngestTab.tsx#L43), [:137](frontend/src/components/IngestTab.tsx#L137)).
- **The backend** re-verifies any override that is not `rejected` with `confidence=1.0` ([verifier.py:255](backend/domain/verifier.py#L255)).
- **So** a row blocked only by `LOW_CONFIDENCE` comes back `approved`, even though its decision was still `needs_review`.

Probe: a stub LLM returns Hemoglobin with `confidence=0.5`, then the row is committed with the exact payload the UI builds.

```text
[staged] decision: needs_review | issues: ['LOW_CONFIDENCE']
[commit untouched needs_review row] inserted: 1 skipped: 0
```

The mock always reports confidence of 0.92 or more, so the tests never hit this. With a live LLM, it means the confidence gate does nothing.

**Fix:**
- Send only the rows the user changed.
- In `apply_human_override`, return early for `needs_review`, and set `confidence=1.0` only when the human chose `approved`.
- Add a test that commits an untouched low-confidence row.

#### B2. The evidence check is not tied to the row (High)

> **Re-review: Partial.**
> - The three probes below now all go to review.
> - Per-test plausibility ranges catch unit mix-ups: 110 read as mmol/L becomes 1982 mg/dL and is flagged `IMPLAUSIBLE_VALUE`.
> - A snippet that spans two lines still lets a swapped value through. See [N1](#n1-two-line-evidence-snippets-get-past-the-evidence-check-medium).
>
> **Third pass: still Partial.** N1 is fixed. But a row from another test that shares a word with this one (LDL from the HDL line) is still auto-approved. See [N11](#n11-a-row-from-another-test-that-shares-a-word-still-passes-medium).
>
> **Fourth pass: Fixed** (N11 fixed by the reviewer). The evidence must be one source line whose label names the row's own test, with the value in its result position, and the unit and range on that line.

[verifier.py:38-59](backend/domain/verifier.py#L38) checks that the value string appears *anywhere* in the PDF text, and that *any* 2-character token of the test name appears anywhere. It does not check:

- that the value sits on the same line as the test name;
- that `evidence_snippet` exists in the source at all;
- that `raw_unit` is the unit printed for that row ([:148](backend/domain/verifier.py#L148));
- that `raw_ref_interval` was printed at all ([:168](backend/domain/verifier.py#L168)).

Probe results (source: `Hemoglobin | 15.4 …` and `Potassium | 4.1 …`):

```text
Hemoglobin = 4.1 (Potassium's value) verified?            True
Potassium 4.1 with invented range 4.5-9.0              -> ('approved', 'low')
Glucose 110 mg/dL extracted as mmol/L                  -> ('approved', 1982.002, 'high')
```

So a swapped value, an invented range or a wrong unit is auto-approved, and none of them reach the review queue. A crafted PDF (prompt injection in the report text) could cause the same thing on purpose.

**Fix:**
- Require `evidence_snippet` to be found in the source text (after whitespace normalisation).
- Require that value, unit and range all appear inside that snippet.
- Add a plausibility bound per assay, for example glucose 10–1000 mg/dL, so that unit mix-ups land in review.

#### B3. Citation check is loose (High)

> **Re-review: Fixed.**
> - Empty and partial quotes now fail. Numbers and dates in the prose are checked, and an answer with numbers but no citations fails.
> - The UI shows "No citations" instead of "Sources checked" when there is nothing to check.
> - The prose check compares against the whole record, so a number taken from a different test still passes. See new finding [N6](#n6-prose-numbers-are-checked-against-the-whole-record-not-the-test-low).

[qa_service.py:40](backend/analytics/qa_service.py#L40) treats a citation as valid when `v in quoted or quoted in v`.

```text
citation quoted_value='' verified?                  True
citation quoted_value='1' verified?                 True   (stored value 14.8)
prose-only invented number -> verification_passed   True
```

Only the `citations` list is checked. The `answer` text can state any number. An answer with zero citations passes too, and the UI then shows a green "Sources checked".

**Fix:**
- Require exact matches after normalisation, and reject empty quotes.
- Pull every number and date out of `answer` and match it against the snapshot.
- Treat "no citations but has numbers" as a failure.

#### B4. Graded-band labels are misread (Critical)

> **Fixed** by the reviewer, before the team's round. Re-checked in the re-review, but this is not an independent check.
> - Labels now match whole words. Opposite-meaning phrases are checked first: "below normal", "above normal", "abnormal" and "undesirable".
> - Each band keeps its own strict or inclusive bounds.
> - Covered by `tests/test_graded_bands.py`.
> - Rows saved before the fix keep their old flag until they are imported again.
> - Still open: risk-style labels such as "Low risk <1" score as `low`. The old code did the same.

[intervals.py:59-69](backend/domain/intervals.py#L59) uses substring checks in a fixed order:

```text
band label 'Insufficient'  -> normal     ("sufficient" is inside "insufficient")
band label 'Abnormal'      -> normal     ("normal" is inside "abnormal")
band label 'Undesirable'   -> normal
band label 'Below normal'  -> normal
Vitamin D 25 on "Deficient <20; Insufficient 20-30; Sufficient 30-100" -> normal
```

The test only uses the label "Borderline", so it passes.

The boundaries are also wrong. A `<20` band is treated as `<=20` ([:208-209](backend/domain/intervals.py#L208)), so a value of exactly 20 is scored "Deficient" instead of "Insufficient".

**Fix:**
- Match whole words, and check the negative labels first (`insufficient`, `abnormal`, `undesirable`, `below`).
- Keep the strict or inclusive flag on each band, as the `upper`/`lower` kinds already do.
- Add tests for each label and for each boundary.

#### B5. The demo's graded Vitamin D is unscored and inflates the KPI (High)

> **Re-review: Fixed.**
> - The clipped cell is rebuilt from the page text, so Jan 2024 Vitamin D reads the full range and scores `normal`.
> - `unscored` on either side never counts as a flip.
> - The KPI still says 3, but now all three are real: Potassium, SGOT, and Vitamin D (Oct 2024's 26.2 would be "Borderline" on the Jan 2024 scale).
> - Covered by `tests/test_golden_demo.py`.

- **Cause:** pdfplumber clips the table cell to `Deficient <20; Borderline 20-30; Sufficient`. The `30-100` part is lost, although the page text has the full string ([pdf_reader.py:54-64](backend/ingestion/pdf_reader.py#L54)). The mock provider reads only the table blocks ([mock_provider.py:58](backend/llm/mock_provider.py#L58)).
- **Result:** with the default provider, 45.5 ng/mL falls "outside parsed graded bands" and is stored as `unscored`.
- **Knock-on effect:** the drift audit counts *any* status difference as a prevented false flag, including `unscored` vs `normal` ([engine.py:139-144](backend/analytics/engine.py#L139)). So the overview card says "3 false flags prevented" when the real number is 2.

The unit test parses a hand-written clean string, so it cannot see this.

**Fix:**
- Fall back to the page-text line when a table cell looks clipped.
- Do not count `unscored` on either side as a "flip".
- Add an end-to-end test that asserts the Jan 2024 Vitamin D flag after `load-all`.

#### B6. "Approve" does not always mean "saved" (Medium)

> **Re-review: Fixed.**
> - The server returns 422 `UNAPPROVABLE_ROWS` and names the rows. Approve stays disabled until the blocking issue is fixed.
> - In the app, a bad unit got a clear error and nothing was saved. After I fixed the unit, "Save 3 approved results" saved exactly 3.

- When a human approves a row that still has a blocking issue (an unmapped test with no code chosen, or `UNPARSABLE_VALUE`), the row quietly goes back to `needs_review` ([verifier.py:266-270](backend/domain/verifier.py#L266)). The commit then skips it.
- The UI had already counted it in "Save N approved results" ([IngestTab.tsx:157](frontend/src/components/IngestTab.tsx#L157)).
- Seen in the app: the button said "Save 2 approved results", and the result was "Added 1 … skipped 3".

**Fix:** return a 422 that names the rows which cannot be approved, or disable "Approve" until the blocking issue is fixed.

#### B7. A printed but unparsed range is reported as "not printed" (Medium)

> **Re-review: Fixed as suggested.** There is a new `unparsed` kind and a blocking `UNPARSED_REFERENCE_INTERVAL` issue with an honest message. But the suggestion had a hole: nothing lets a human clear this issue, so these rows can now only be skipped. See [N2](#n2-rows-with-an-unparsed-range-can-never-be-saved-medium).

- Any range the parser does not know becomes `kind="missing"` ([intervals.py:168](backend/domain/intervals.py#L168)). That includes `13.0 - 17.0 g/dL`, `Up to 40`, and `<5.7 %`.
- The issue text then says "Report did not print a reference interval" ([verifier.py:169-176](backend/domain/verifier.py#L169)). It is only a *warning*, so the row is auto-approved as unscored.
- This hides parser gaps as if they were lab behaviour.

**Fix:** add an `UNPARSED_REFERENCE_INTERVAL` issue with `blocking` severity, and keep "missing" for truly empty ranges.

#### B8. Longitudinal rules give wrong answers in normal use (Medium)

> **Re-review: Fixed.**
> - After the one-test printout, "not in latest" stays at 8 of 25 (it was 24 of 25). "Latest" now means the latest full panel ([engine.py:66](backend/analytics/engine.py#L66)).
> - "Persistent" needs the latest two or more results out of range in a row ([:231](backend/analytics/engine.py#L231)).
> - A unit change is compared with a tolerance, so the glucose mg/dL vs mmol/L case is no longer drift.
> - Results are kept as history, and the current one is picked when read. An old-format database migrates with all 73 results and 5 reports unchanged.

- **"Not measured in latest" uses the single latest date across everything** ([engine.py:44-45](backend/analytics/engine.py#L44), [:183](backend/analytics/engine.py#L183)). In the app, I committed the one-test "failure" printout dated 2026-09-15, and 24 of 25 tests flipped to "not in latest". The Q&A abstention and the doctor brief then repeat this. Compare per panel or lab package, or per assay against its usual interval.
- **"Persistent" means out of range two or more times *ever*** ([engine.py:181-182](backend/analytics/engine.py#L181)). Two highs in 2019 and four normal results since then still count as "persistent". Use consecutive or recent results.
- **A unit change alone reads as a range change.** Glucose `70 - 99` mg/dL against `3.89 - 5.50` mmol/L (70.1–99.1 after conversion) is listed as drift, because the signatures are compared as exact strings after rounding ([engine.py:111-125](backend/analytics/engine.py#L111)). Compare with a tolerance.
- **One value per `(collection_date, canonical_code)`** ([repository.py:94](backend/storage/repository.py#L94)) together with `INSERT OR REPLACE` ([:297-299](backend/storage/repository.py#L297)) means a second lab on the same day, or a corrected report, silently replaces the earlier value. No history is kept. Store all observations and pick a "current" one at read time.

#### B9. Commit is not idempotent (Medium)

> **Re-review: Fixed.**
> - A re-commit returns 409 `ALREADY_COMMITTED`.
> - A second "Load all 3 reports" leaves 4 reports and 73 results as they were. Report rows are created only when a result is stored.
> - `DELETE /api/reports/{id}` removes a report and its results (73 → 52 in the probe). But the UI has no button for it yet: see [N10](#n10-delete-one-report-has-no-button-low).

- `commit_staged_import` never checks `status == "committed"` ([pipeline.py:105-109](backend/ingestion/pipeline.py#L105)).
- A report row is inserted before the code knows whether any observation will win the merge ([repository.py:235-250](backend/storage/repository.py#L235)).

```text
re-commit a committed stage -> HTTP 200, reports 5 -> 8
reports after a second "Load all 3 reports" -> 13
```

The "Load all 3 reports" button can be clicked again at any time, so this is reachable from the UI. There is also no way to delete one bad import. Reset wipes everything.

**Fix:** return 409 on a re-commit, create report rows only when they get at least one observation, and add `DELETE /api/reports/{id}`.

#### B10. Smaller logic issues (Low)

> **Re-review: Partial.**
> - **Done:** the dead variable, a duplicate-alias check at load, doctor questions built from the record, and `unscored` for rows with unit or value problems ("Glucose 5.8 weird_u" is now `unscored`).
> - **Not done:** the refusal regex is unchanged ([qa_service.py:14](backend/analytics/qa_service.py#L14)), and the probe gives the same results as before. Rows with an unmapped or ambiguous test are also still scored before review: Zymogen-X 5.8 against 10–50 shows `low`.
>
> **Third pass: Fixed.**
> - The regex now refuses "Am I diabetic?", "Should I start statins?" and "Is my thyroid failing?", and still answers "What does 'diagnostic' mean…".
> - Unmapped and ambiguous rows are `unscored` before review.
> - Leftovers (Low): "Am I pre-diabetic?" and "Is this cancer?" are not refused, and README line 40 still calls the regex "deterministic".

- **Dead variable.** `was_converted` is computed and then ignored ([registry.py:101-104](backend/domain/registry.py#L101)).
- **Alias clashes are silent.** A clash in the registry JSON just overwrites the earlier entry ([registry.py:68-71](backend/domain/registry.py#L68)). Fail at load on duplicate aliases.
- **The refusal regex is a short deny-list** ([qa_service.py:14-17](backend/analytics/qa_service.py#L14)). It misses "Am I diabetic?", "Should I start statins?" and "Is my thyroid failing?". It also blocks "What does 'diagnostic' mean on my report?". The LLM prompt is the real second layer, so say so in the docs rather than calling this a deterministic gate.
- **The mock's doctor-brief questions are hard-coded** for the demo data ([mock_provider.py:393-398](backend/llm/mock_provider.py#L393)): "Uric Acid, Triglycerides, Lymphocytes…", "Free T3/T4 to Total T3/T4…". With any other data, the default mode shows claims that are not in the record, and nothing checks them. Build them from `snapshot`.
- **Flags are shown on blocked rows.** A row with an unknown unit is still scored against the range using the raw number. In the UI, "Glucose 5.8 weird_u" shows **high**. Score it `unscored` until the blocking issues are cleared.

### Architecture

For a local, single-user challenge app, the layering is mostly right: `ingestion → domain → storage → analytics → API`, with the LLM behind a `Protocol` and the registry as data. The gaps:

> **Re-review: Partial.**
> - Item 5 is fixed: the upload runs in a thread pool.
> - Item 6 is better: the adapters now have a deadline and retries.
> - Items 1–4 and 7 are still open, and the team lists them as open too.

1. **The API contract is loose.**
   - `LongitudinalSnapshot.reports`, `persistent_flags`, `assay_splits_preserved`, `not_measured_in_latest` and `unscored_observations` are all `list[dict]` ([schemas.py:175-183](backend/schemas.py#L175)).
   - The frontend types in `types.ts` are a hand-written copy.
   - Define Pydantic models for each, and generate the TS types from OpenAPI.
2. **`schemas.py` does four jobs.** It holds the LLM contract, domain models, API DTOs and telemetry. The domain imports it, so the domain depends on the API shape. Split it into `domain/models.py` and `api/dto.py`.
3. **"Swap to Postgres" is not a seam yet.**
   - Analytics and QA take the concrete `LabLensRepository`.
   - The repository uses SQLite-only `INSERT OR REPLACE`.
   - There is no schema versioning; it is `CREATE TABLE IF NOT EXISTS` only.
   - Add a small repository interface and a migration tool (Alembic, or numbered SQL files).
4. **Importing `backend.main` has side effects.** `app = create_app()` runs at import time ([main.py:223](backend/main.py#L223)). It reads `.env`, builds the provider (raising if a key is missing) and creates `data/lablens.db` in the current folder. The tests import it, which is why a `data/lablens.db` appears in the repo after a test run. Use `uvicorn --factory backend.main:create_app`.
5. **One blocking handler on the event loop.** `upload_pdf` is `async def` but calls the sync pdfplumber and sync httpx ([main.py:120-139](backend/main.py#L120)). See [R1](#r1-uploads-freeze-the-whole-api-high).
6. **The LLM adapters are thin but unbounded.** See [R1](#r1-uploads-freeze-the-whole-api-high) and [R2](#r2-llm-adapter-robustness-medium). They also rely on the model's *self-reported* `confidence` as a safety gate. That number is not calibrated, so treat it as a hint and lean on the deterministic checks (B2).
7. **The snapshot is rebuilt from a full table scan** on every `/api/longitudinal`, `/api/brief` and `/api/qa` call. That is fine at about 200 rows. Note it in the README limits, next to SQLite.

### Security and privacy

#### S1. Gemini API key is written to logs (High)

> **Re-review: Fixed.** The key goes in the `x-goog-api-key` header. In the probe it was not in the URL or in any log line. The `httpx` and `httpcore` loggers are set to WARNING.

- The key is sent as `?key=…` ([providers.py:183-186](backend/llm/providers.py#L183)).
- httpx logs every request URL at INFO.
- `main.py` turns INFO on for all loggers ([main.py:32-35](backend/main.py#L32)).

Probe:

```text
httpx HTTP Request: POST https://generativelanguage.googleapis.com/v1beta/models/m:generateContent?key=FAKE_KEY_123 "HTTP/1.1 200 OK"
```

**Fix:** send the `x-goog-api-key` header, and set the `httpx` logger to WARNING.

#### S2. Destructive and costly endpoints have no protection (Medium)

> **Re-review: Partial.**
> - A new middleware blocks writes from other origins, and requires `X-LabLens: 1` from allowed ones. Probe: an evil origin got 403; an allowed origin got 403 without the header and 200 with it.
> - `allow_credentials` is off.
> - Two gaps remain: see [N7](#n7-two-gaps-in-the-cross-origin-guard-low).
>
> **Third pass: Fixed.** N7 is fixed. The per-launch token is not needed: the custom header forces a browser preflight, and the Origin check also stops writes from a DNS-rebinding page. A Host header check is still worth adding so such a page cannot *read* results (Low).

- There is no auth. That is fine for a local-first app bound to 127.0.0.1.
- But `POST /api/reset` ([main.py:215-218](backend/main.py#L215)) needs no body or header (probe: `200`). So does `/api/demo/load-all`. `/api/ingest/upload` takes a plain multipart form.
- That makes all three "simple requests". A page on any site can send them with `fetch(…, {mode: "no-cors"})`. CORS only stops the page from *reading* the reply; the request itself still runs. Newer Chrome local-network protections may block or prompt for this, but that is not something to rely on.
- With a paid provider, a hostile page could also run up token costs.
- `allow_credentials=True` is not needed, since there are no cookies.

**Fix:** require a custom header (for example `X-LabLens: 1`) or JSON bodies on every state-changing route, add a per-launch token, and ask for confirmation on Reset ([A6](#a6-reset-deletes-all-data-with-no-confirmation)).

#### S3. Filenames leak into telemetry and the LLM prompt (Medium)

> **Re-review: Fixed.**
> - Telemetry and logs store a hashed `file_ref` instead of the name.
> - The Q&A prompt now holds only clinical fields: no file names and no evidence snippets.
> - Small leftover: the raw file name is still kept in the local `reports` and `staged_imports` tables ([repository.py:67](backend/storage/repository.py#L67), [:105](backend/storage/repository.py#L105)).

Lab PDFs are often named after the patient (`Aarav_Mehta_CBC.pdf`). The filename is:

- stored in telemetry `detail_json` ([pipeline.py:49](backend/ingestion/pipeline.py#L49), [:95](backend/ingestion/pipeline.py#L95));
- stored in `reports` and `staged_imports`;
- shown in the Telemetry table;
- sent to the cloud LLM in every Q&A and brief, because `snapshot.reports` holds whole report rows ([providers.py:49-61](backend/llm/providers.py#L49)).

This breaks the README's "zero raw identifiers leave the machine" and the Telemetry tab's "never names".

**Fix:** keep a hash or a generic label, and send the LLM only the fields it needs.

#### S4. The PII scrubber only knows one header format (Medium)

> **Re-review: Fixed for labelled fields.**
> - The same probe line now gives 6 redactions, with nothing left behind.
> - Result-table lines, `Lab Name:` and `Test Name:` are not touched.
> - A name with no label (`Mr. Aarav Mehta, 34 Y / M`) still passes. That is the limit of a label-based scrubber, so the allow-list idea below still stands.

The patterns need exact labels such as `Patient Name:`, `DOB:` and `Accession ID:` ([pii_scrubber.py:14-45](backend/ingestion/pii_scrubber.py#L14)). Phone numbers must be 10 digits in a 5+5 pattern.

Probe input: `Name: Aarav Mehta | Pt. Name : Riya Shah | Date of Birth: 14/03/1994 | UHID: 88231 | Mob: +1 (415) 555-0134 | Address: 12 MG Road, Pune`.

Result: **0 redactions**. Everything above would go to the cloud LLM.

The README says the scrubber is heuristic, but the UI says "personal details removed before AI" with a count, which reads as a guarantee.

**Fix:**
- Widen the label list: `Name`, `Pt`, `Date of Birth`, `UHID`, `MRN`, `Lab No`, `Sample ID`, `Mob`, `Address`, `Age/Sex`.
- Add international phone formats.
- Consider an allow-list approach: send only the result table lines to the LLM, not the header block.

#### S5. Smaller items (Low)

> **Re-review: Partial.**
> - **Done:** the upload is read in 64 KB chunks with a 15 MB cap, and PDF and provider errors no longer send internal text to the client.
> - **Not done:** the note on plain-SQLite storage, and a time limit for `staged_imports.redacted_text`.
>
> **Third pass: still Partial.** Committed stages now drop their redacted text ([repository.py:363](backend/storage/repository.py#L363)). Uncommitted stages keep it with no time limit, and the README has no storage note.

- **Internal error text reaches the client.** Messages include raw exception text and provider response bodies: `Could not parse PDF … {exc}`, and `resp.text[:300]`.
- **Health data sits in plain SQLite on disk.** That is fine for local use, but say so, and keep `staged_imports.redacted_text` for a limited time only.
- **The upload is read fully into memory before the 15 MB check** ([main.py:128-133](backend/main.py#L128)). Check `Content-Length` first, or read in chunks.

### Reliability and performance

#### R1. Uploads freeze the whole API (High)

> **Re-review: Fixed.**
> - The upload runs in a thread pool.
> - Each provider has one overall deadline and one shared `httpx.Client`.
> - Probe: OpenRouter with five slow 429 replies and a 1 s deadline stopped after 1.2 s.

`upload_pdf` is `async def` but does blocking work ([main.py:120-139](backend/main.py#L120)). While it runs, every other request waits, including the UI's `refreshAll`.

With OpenRouter, the worst case is very long. It is 5 candidate models × 90 s timeout × 2 JSON attempts (plus a retry when a parameter is rejected), with no overall deadline ([providers.py:82-104](backend/llm/providers.py#L82), [:273-323](backend/llm/providers.py#L273)).

**Fix:** make the handler `def`, or wrap the work in `run_in_threadpool`. Add one overall deadline per call, and reuse a single `httpx.Client`.

#### R2. LLM adapter robustness (Medium)

> **Re-review: Partial.**
> - **Done:**
>   - The model used is returned, not stored on the shared provider.
>   - `stop_reason == "max_tokens"` raises a clear error.
>   - 429 and 5xx replies are retried with backoff.
>   - The prompt is compact: about 28,600 characters for the demo record.
> - **Not done:** the default model IDs are unchanged ([providers.py:250](backend/llm/providers.py#L250)), and there is no startup check.
> - **New:** a connect error escapes unwrapped; see [N8](#n8-an-openrouter-connect-error-escapes-unwrapped-low).
>
> **Third pass: still Partial.** N8 is fixed. The default model IDs and the missing startup check are unchanged.

- **Shared state is mutated per request.** `OpenRouterProvider` sets `self.model` on every call ([providers.py:319](backend/llm/providers.py#L319)). The provider is shared across threadpool requests, so telemetry and `/api/health` can show the wrong model under concurrency. Return the model used instead of storing it.
- **Anthropic output can be cut off.** The extraction call uses `max_tokens=4096` and never checks `stop_reason` ([providers.py:227](backend/llm/providers.py#L227)). A long report produces cut-off JSON, fails twice, and returns a 502. Check `stop_reason`, and raise the limit for extraction.
- **No retry or backoff on 429/5xx** for the OpenAI, Gemini and Anthropic adapters.
- **The default model IDs are old or short-lived:** `gpt-4o-mini`, `claude-3-5-haiku-latest`, `gemini-2.5-flash`, and the OpenRouter `:free` list. Check that each one is still served. Fail at startup with a clear message if it is not.
- **The snapshot is sent as `indent=2` JSON**, with evidence snippets and report rows included. The prompt size grows with history. Send compact JSON with only the fields the model needs.

### Observability

> **Re-review: Partial.**
> - Commits are timed, and zeros are left out of the average: 0 of 17 events had 0 ms.
> - Logs use a real JSON formatter, so a message with quotes now parses.
> - Failed ingests no longer add a warning.
> - `warnings_count` still mixes rows needing review with citation warnings.
>
> **Third pass: Fixed.** Telemetry now reports `review_flags_count` and `citation_warnings_count` separately, and the System health tab shows both.

- **Average latency is pulled down by fake zeros.** Commit events are logged with `latency_ms=0` ([pipeline.py:128-134](backend/ingestion/pipeline.py#L128)), and the average includes them ([repository.py:408](backend/storage/repository.py#L408)). In my run, 7 of the last 30 events had latency 0. Time the commit, or leave zeros out of the average.
- **`verification_warnings_count` mixes three meanings:** rows needing review, failed ingests (each counted again here) and citation warnings. Split it into separate counters.
- **Log format is hand-built JSON** via a `%(message)s` string. A message that contains a quote breaks the JSON (you can see this in the httpx lines). Use a real JSON formatter.

---

## Frontend

### Accessibility (WCAG 2.2 AA)

What I checked: a script over the loaded Overview screen covering contrast, labels, headings, landmarks and text sizes; the review table controls; the keyboard path; and the layout at 375×812. I did not use a screen reader and did not run axe.

**Passed:**

- **Text contrast.** 111 text nodes were sampled on the Overview. The only three the script flagged sit on the dark blue gradient card, where it cannot read the background; by eye they read fine. Body grey `#565b66` on white is about 6.8:1.
- **Structure.** One `h1`; `header`, `main` and `footer` landmarks; `lang="en"`.
- **Focus.** A global `:focus-visible` ring, 3 px in `#355d80`.
- **Flags and motion.** Flag chips pair colour with an icon. Reduced motion is respected.
- **Controls.** Icon buttons have labels. Tap targets are at least 24 px (the smallest button is 26 px). No sideways scroll at 375 px.

**Issues:**

#### A1. Review-table controls have no label (High)

> **Re-review: Fixed.** The select and the input are labelled "Test for T3" and "Unit for Fasting Glucose" (checked in the DOM).

- The "Choose the test…" `<select>` ([IngestTab.tsx:431-447](frontend/src/components/IngestTab.tsx#L431)) has no label, so screen readers announce it by whatever option is selected.
- The unit `<input>` ([:451-462](frontend/src/components/IngestTab.tsx#L451)) relies on its placeholder alone.

Confirmed in the DOM: neither has a `<label>`, `aria-label` or `aria-labelledby`. (1.3.1, 3.3.2, 4.1.2)

**Fix:** use `aria-label={`Test for ${row.raw_test_name}`}` and `aria-label={`Unit for ${row.raw_test_name}`}`.

#### A2. "Approve" / "Skip" buttons have no row context (Medium)

> **Re-review: Fixed.** The buttons are labelled "Approve T3" and "Skip T3", inside a group labelled "Decision for T3".

Every row has identical "Approve, toggle button" and "Skip" buttons ([IngestTab.tsx:472-491](frontend/src/components/IngestTab.tsx#L472)). A screen-reader user cannot tell which test a button acts on.

**Fix:** add `aria-label={`Approve ${row.raw_test_name}`}`, or put the controls in a `role="group"` labelled by the test name.

#### A3. Status changes are not announced (Medium)

> **Re-review: Fixed.**
> - The busy text, the notes and the header pill are `role="status"`, and the offline banner is `role="alert"`.
> - In the app, a new Q&A answer took focus on its heading, and the live region said "Answer ready for How has my glucose changed since 2024?".

None of the following is in a live region, so screen-reader users get no feedback:

- the upload busy text "Reading your report…";
- the demo-loaded notice, and the "Saved to your history" summary ([IngestTab.tsx:234-248](frontend/src/components/IngestTab.tsx#L234), [:274-295](frontend/src/components/IngestTab.tsx#L274));
- new Q&A answers ([QATab.tsx:296-298](frontend/src/components/QATab.tsx#L296));
- the "Can't reach the server" banner ([App.tsx:512-517](frontend/src/App.tsx#L512));
- the header "Offline / N results stored" pill.

The only live regions in the app are the 3D date summary and the `role="alert"` error boxes. (4.1.3)

**Fix:** add `role="status"` to the success notes and the pill, `role="alert"` to the offline banner, and move focus to the new answer card's heading.

#### A4. The tabs are not exposed as tabs (Medium)

> **Re-review: Fixed.**
> - The sections now use the tabs pattern, with arrow keys and Home/End, and each tab has a `#hash` URL.
> - In the app, the right arrow moved to Trends and set `#trends`, and Back returned to Ingest.

- The four section buttons switch panels but are marked `aria-current="page"` ([App.tsx:194-223](frontend/src/App.tsx#L194)).
- There is no URL per section, so refresh and the back button lose your place, and sections cannot be linked.

**Fix:** either use real routes (`/ingest`, `/trends`, …) and keep `aria-current`, or use the tabs pattern: `role="tablist"`, `tab`, `aria-selected`, `aria-controls`, a `tabpanel`, and arrow-key support.

#### A5. Chart status is shown by colour only (Medium)

> **Re-review: Fixed.**
> - Points use ▲ ▼ ◆ ● ◌ shapes; I saw the triangles on the Lymphocytes chart.
> - The legend lists all five.
> - The chart has `role="img"` with a summary.
> - The unscored grey is now `#646b75`, about 5.4:1 on white.

- Trend points are red, amber, green or grey dots with no shape difference ([TrendsTab.tsx:372-382](frontend/src/components/TrendsTab.tsx#L372)) (1.4.1).
- The grey `#b2b5b7` dot for "unscored" is about 2.1:1 on white (1.4.11).
- The legend has no entries for "borderline" or "unscored".
- The chart SVG has no name. The table below the chart does give the same data as text, which helps.

**Fix:** use different marker shapes (the ▲ ▼ ● ◆ ◌ already used in the chips), add `role="img"` with an `aria-label` summary, and point to the table.

#### A6. Reset deletes all data with no confirmation

> **Re-review: Fixed.** There is now a confirm dialog that says how many reports and results will be deleted, and it handles errors. The dialog itself does not manage keyboard focus: see new finding [N3](#n3-the-reset-dialog-does-not-manage-focus-medium).

- One click on "Reset" wipes every report and result ([App.tsx:152-155](frontend/src/App.tsx#L152), [:233-235](frontend/src/App.tsx#L233)). There is no undo and no error handling.
- WCAG 3.3.4 (Error Prevention: Legal, Financial, Data) asks that deleting user data can be reversed, checked or confirmed.

**Fix:** add a confirm dialog that states what will be deleted. Better still, add an export first.

#### A7. Hover-only content (Medium)

> **Re-review: Fixed.** The evidence snippet and the telemetry detail now have "Show full source line" and "Show detail" toggles, with `aria-expanded`.

- The evidence snippet (the key audit trail) is cut to one line, with the full text only in a `title` tooltip ([IngestTab.tsx:379-384](frontend/src/components/IngestTab.tsx#L379)).
- The same applies to telemetry details and the 2D rack tubes.
- Keyboard and touch users cannot read the full text.

**Fix:** use an expandable row or a "Show source line" toggle.

#### A8. Weaker focus on text fields (Low)

> **Re-review: Fixed.** `.field:focus` and the Q&A box now use a 3 px `--cap-deep` outline.

- `.field:focus` removes the global ring and uses a 1 px `#619abf` border (about 3:1) plus a pale sky glow (under 2:1) ([index.css:238-242](frontend/src/index.css#L238)).
- The Q&A input sets `focus:outline-none` and changes only the parent's 1 px border ([QATab.tsx:255-262](frontend/src/components/QATab.tsx#L255)).

This is visible, but it is the weakest focus state in the app. **Fix:** keep the 3 px `--cap-deep` ring on fields too.

#### A9. Small items (Low)

> **Re-review: Fixed.**
> - The rack has `role="img"`, and the empty state uses `h2`.
> - Telemetry shows a clear message when the backend is offline.
> - There is still no skip link, which stays optional.

- **`aria-label` on a plain `div`** in `SampleRack` ([SampleRack.tsx:62](frontend/src/components/SampleRack.tsx#L62)) is ignored by assistive tech. Add `role="img"`, or move the text into the content.
- **Heading levels are skipped.** The Trends empty state uses `h3` straight under the `h1`.
- **No skip link.** That is minor, since the header has only six controls.
- **Telemetry loading never ends when the backend is offline.** It shows "Loading telemetry…" forever, with no error state ([TelemetryTab.tsx:11-17](frontend/src/components/TelemetryTab.tsx#L11)).

### Look and feel

The "clinical glass" system is coherent:

- It uses one token palette in `@theme`.
- Radii, pills and button styles are consistent.
- Big thin "readout" numbers give clear hierarchy.
- Motion is calm, and the empty states are good.
- The mobile layout holds up.

The points below are about clarity for a health app more than about taste.

#### L1. The hero space goes to the least useful view

> **Re-review: Partial.**
> - `recharts` now loads with the Trends tab, so the main bundle fell from 760 kB to 320 kB (225 → 107 kB gzipped).
> - The 3D rack is still the hero, and its 859 kB chunk still loads on the first tab.

- The 3D rack takes the largest panel on the first screen but encodes one thing: results per date.
- On mobile it pushes the actual results below the fold.
- It costs an extra **859 kB (231 kB gzipped)** chunk. It is lazy-loaded, but it loads on the default tab, so in practice it always loads.
- Meanwhile the main bundle is **760 kB (225 kB gzipped)**, and Vite warns about it.

**Suggestion:** make the rack a small strip or move it to a secondary view, and lead with the record. Split `recharts` out to the Trends tab.

#### L2. Decoration on clinical numbers

> **Re-review: Partial.** Data cards no longer tilt; only the blue feature card does. The headline still animates word by word on every tab switch ([App.tsx:87](frontend/src/App.tsx#L87)).

- `Tilt` makes every data card rotate and glare under the pointer ([ui.tsx:116-161](frontend/src/ui.tsx#L116)), so numbers move while you read them.
- The headline also animates word by word on every tab switch.
- Keep tilt for the one blue feature card at most.

#### L3. Small text carries important data

> **Re-review: Open** (not part of this round). The source still has 18 `text-[12.5px]`, 4 `text-[11.5px]` and 2 `text-[11px]` classes.

- On the Overview, 22 text nodes are at 11.5 px and 12 at 12.5 px. They include flag chips, dates, counts and the "Not in latest" tags. Icon glyphs inside chips render at 9.2 px.
- Lab-result users skew older. Set a floor of 13–14 px for anything with meaning.

#### L4. Chart reads time and ranges wrongly

> **Re-review: Fixed.**
> - The X axis is a time scale. In the app, the two 9-month gaps are about 200 px each and the 12-month gap is 286 px.
> - The band steps.
> - Censored values are hollow markers.
> - The Y axis shows the unit.
> - The default chart is the first test with a range change.
> - There is a new small bug in the tooltip: see [N4](#n4-chart-tooltip-shows-the-range-as-one-number-low).

- **The X axis is a category axis** ([TrendsTab.tsx:310-316](frontend/src/components/TrendsTab.tsx#L310)). Nine months and twelve months are drawn the same width, which bends slopes. Use a time scale.
- **The range band is drawn with `type="linear"`** ([:333-344](frontend/src/components/TrendsTab.tsx#L333)), so it slopes between reports and shows ranges no report ever printed. The caption below it says the band "steps". Use `stepAfter`.
- **Censored values such as `<10.00` are plotted as exact points** at 10 ([:82-93](frontend/src/components/TrendsTab.tsx#L82)). The overview already filters these out; the chart should too, or draw them as an open marker at the limit.
- **The Y axis has no unit label.**
- **The default chart is hard-wired to `"potassium"`** ([:57-61](frontend/src/components/TrendsTab.tsx#L57)). That is demo logic in product code.

#### L5. Colour meanings overlap

> **Re-review: Partial.**
> - **Fixed:** the KPI is no longer amber, the "Range on that report" dot is neutral, and the share meters no longer look like range bars.
> - **Still the same:** amber means both low and borderline, and red means both high and abnormal.

- **Amber means many things:** low and borderline, "Failure test" fixtures, "Range changed", and the *positive* "False flags prevented" KPI ([TrendsTab.tsx:116-120](frontend/src/components/TrendsTab.tsx#L116)).
- **Red means both "high" and "abnormal".**
- **The range-bar visual means two things.** It shows a reference range, and it is reused as a "share of tests" meter ([App.tsx:448-453](frontend/src/App.tsx#L448), [:464-469](frontend/src/App.tsx#L464)).
- **The "Range on that report" label always has a green dot**, which hints "fine".

Keep status colours for status only.

#### L6. Out-of-range values are clamped silently

> **Re-review: Fixed,** with "‹ below scale" and "above scale ›" cues. The cue overlaps the bound label: see [N5](#n5-above-scale-overlaps-the-bound-label-low).

On the range bar, a value past the track end is pinned to the edge. For example, Lymphocytes 48.2 against 20–40 sits at the far right, and nothing says it is off the scale. Add an arrow or "beyond range" cue.

#### L7. Copy is written for the challenge judges, not for patients

> **Re-review: Partial** (not part of this round). Telemetry times now say UTC. Still shown: "Abstention Guardrail" and "Non-Diagnostic Refusal" ([QATab.tsx:25](frontend/src/components/QATab.tsx#L25)), `pdfplumber`, and the "Build at Damco Challenge" footer.
>
> **Third pass: still Partial.** "Abstention Guardrail", "Non-Diagnostic Refusal" and `pdfplumber` are gone. The Damco footer ([App.tsx:714](frontend/src/App.tsx#L714)) remains, and the raw issue codes and mixed date formats were not checked this round.

- **Engineering terms reach users:** "Abstention Guardrail" and "Non-Diagnostic Refusal" ([QATab.tsx:19-32](frontend/src/components/QATab.tsx#L19)), raw issue codes (`AMBIGUOUS_ASSAY`), lowercase enum flags (`unscored`), `pdfplumber`, and "Build at Damco Challenge".
- **Date formats are mixed:** `2026-07-30` in one place and "Jul 2026" in another.
- **Telemetry times are UTC with no zone shown** ([TelemetryTab.tsx:102](frontend/src/components/TelemetryTab.tsx#L102)).

Decide who the audience is. If it is patients, map codes to plain words and use one date format.

#### L8. The dashed drop zone does not accept drops

> **Re-review: Fixed.** In the app, a file dropped on the zone was uploaded and got the right error.

The upload area looks like a drop target ([IngestTab.tsx:171-178](frontend/src/components/IngestTab.tsx#L171)), but it has no `onDrop`. Dropping a PDF makes the browser open the file instead. Add drag-and-drop, or drop the dashed "zone" look.

#### L9. Error and status copy is sometimes wrong

> **Re-review: Fixed.**
> - The error footer now depends on the error code, and errors show `ApiError.message`.
> - Trends lists each unscored row's own reason.
> - The Q&A copy is reworded.
> - Choosing a test no longer approves the row.
> - Small leftover: the error box title still says "Report rejected" for save errors ([IngestTab.tsx:349](frontend/src/components/IngestTab.tsx#L349)).

- **The error box is not specific to the error.** It always says "Report rejected … Recorded in local telemetry as a failed ingest. No AI tokens were spent on it." ([IngestTab.tsx:262-268](frontend/src/components/IngestTab.tsx#L262)). That is false for `LLM_PROVIDER_ERROR` (tokens were spent), `COMMIT_ERROR`, `INVALID_FILE_TYPE` and `FILE_TOO_LARGE`; the last two are never logged.
- **Errors show as raw strings.** Commit, brief and QA errors appear as `Error: …` because `String(err)` is used instead of `ApiError.message`.
- **Trends gives a wrong reason for unscored results.** It lists *every* unscored result under "Not scored, because no range was printed" ([TrendsTab.tsx:519-530](frontend/src/components/TrendsTab.tsx#L519)). Show each row's `flag_reason` instead.
- **The QA tab overstates what the AI sees.** It says the AI "sees only your checked results, never the original PDFs" ([QATab.tsx:233-236](frontend/src/components/QATab.tsx#L233)). Extraction *does* send the redacted PDF text to the AI. Only Q&A is limited to checked results. Reword it.
- **Selecting a test or typing a unit approves the row automatically** ([IngestTab.tsx:433-437](frontend/src/components/IngestTab.tsx#L433), [:455-457](frontend/src/components/IngestTab.tsx#L455)). Approval should be a separate, deliberate click.

---

## Testing and tooling

- **Results (first pass):** `pytest`: **11 passed** in about 3 s. `tsc -b`: passes. `vite build`: passes, with a chunk-size warning (L1).
- **Results (re-review):**
  - `pytest`: **62 passed** in about 15 s, with the same Starlette deprecation warning.
  - `tsc -b`: passes.
  - `vite build`: passes. The main chunk is 320 kB (107 kB gzipped) and `TrendsTab` is 449 kB (121 kB). `SampleViewer3D` is still 859 kB (231 kB), with the size warning.
  - Mock evals: 12/12. The tracked `evals/latest_report.md` was restored after the run.
- **Test changes in this round:**
  - Seven new test files. Two came with my B1/B4 fix (`test_review_queue.py`, `test_graded_bands.py`; 23 tests).
  - The team's five files (28 tests) cover B2, B3, B5–B10, S1–S4, the R1/R2 deadline and retries, and the JSON log formatter. S5 has no test.
  - One existing test, `tests/test_providers.py`, was edited. Its mock now patches `httpx.Client.post` instead of `httpx.post`, to match the shared client, and it gained an assertion that `provider.model` is not changed. Nothing was weakened.
- **Results (third pass):** `pytest`: **72 passed** in about 11 s. `tsc -b` and `vite build` pass, with the same sizes. Mock evals: 12/12, and the tracked report was restored.
  - **New tests:** `tests/test_rereview_fixes.py` adds 10 tests for N1, N2, N6–N9, B10, S5 and the telemetry split.
  - **One changed test:** the B7 test's ranges were swapped for ones that really can't be parsed, because its old examples parse by design now. This is a fair change.
- **The tests check parsers, not pipeline output.** The graded Vitamin D test parses a clean string, so the clipped-cell bug (B5) and the label bug (B4) both get through. *(Re-review: `tests/test_golden_demo.py` now checks pipeline output end to end.)*
- **What to add:**
  - ~~golden assertions after `load-all` for *every* fixture row~~ (done);
  - ~~label and boundary tests for graded bands~~ (done);
  - ~~a commit test using the exact payload the UI sends (B1)~~ (done);
  - property tests for interval parsing (still open);
  - ~~a test for a two-line evidence snippet (N1), and one that saves a row with an unparsed range (N2)~~ (done);
  - ~~a swap between tests that share a word, such as LDL from the HDL line (N11)~~ (done in the fourth pass);
  - ~~a range printed in a different unit from the value (N12)~~ (done in the fourth pass).
- **Results (fourth pass):** `pytest`: **105 passed**. The new `tests/test_n11_n12_fixes.py` adds 33 tests; no existing test was changed. Mock evals: 12/12, and the tracked report was restored. The frontend was not changed.
- **The evals:** the recorded 12/12 run used OpenRouter, which is good. But E10 (refusal) never reaches the LLM, because the regex answers first, and E12 tests the citation checker with a hand-built answer. State which checks exercise the model. Note also that `python -m evals.run_evals` overwrites the tracked `evals/latest_report.md` on every run.
- **The fixtures are too uniform.** Every fixture uses the same header format, so the PII tests only prove that one format works (S4).
- **Frontend:** no tests at all. A few React Testing Library tests for the review table and Q&A states would have caught A1–A3 and B6. *(Re-review: still none. They would also have caught N3–N5.)*
- **Tooling:**
  - There is no linter or formatter config (ESLint, Prettier, ruff), no type checker for Python (mypy or pyright), and no CI workflow.
  - `requirements.txt` is unpinned (`>=`) with no lock file.
  - `pytest` and `reportlab` sit in the runtime dependencies.
  - The tests emit a Starlette deprecation warning about the httpx-based `TestClient`.

---

## Suggested order of work

The first-pass and second-pass lists are done, apart from the items below; see the [third-pass table](#third-pass-status) and the [fourth-pass table](#fourth-pass-status). What is left, in order:

**Needed for sign-off:** nothing. N11 and N12 were fixed in the fourth pass. Before merging, the team should read that diff, because the reviewer wrote it.

1. ~~**N11:** make the evidence check require the row's own test~~ (done).
2. ~~**N12:** when a range carries a unit, require it to match the row's unit, or treat the range as unparsed~~ (done).

**Optional (Low):**

3. **N13–N15:** the delete-dialog wording or trend-row history, focus after a delete, and the Delete buttons on phones.
4. **Small leftovers:** listed under the third-pass findings, and the S5 storage note.
5. **Tooling:** ruff, mypy, ESLint, pinned dependencies, and a CI workflow that runs pytest, `tsc` and the mock evals.
6. **Bigger work, if the app is meant for patients and not only for the challenge:** R2 model checks, L1, L2, L3, L5, L7, and Architecture items 1–4 and 7.

---

## How this review was done

- **Read** every file in `backend/`, `frontend/src/`, `tests/` and `evals/`, plus the README, ARCHITECTURE.md and the configs.
- **Ran** `pytest` (11 passed), `tsc -b` (pass) and `vite build` (pass). I built into a temporary folder, so nothing in the repo changed.
- **Probed** the backend with small scripts that call the real functions and API through `TestClient` with temporary databases. The inputs and outputs are quoted inline above.
- **Ran the app** locally with `LLM_PROVIDER=mock` and a throwaway database, at 1440×900 and 375×812. I loaded the samples, staged and committed the ambiguous fixture, and checked Trends.
- **Not done:**
  - screen-reader testing, axe or Lighthouse;
  - any live LLM provider;
  - re-running `evals/run_evals.py`, which would overwrite the tracked report;
  - load or concurrency testing.
- **Caveat on scope:** findings about real-provider behaviour (B1, R1, R2, S1) come from reading the code plus targeted stubs, not from live calls.

**Second pass (re-review, 2026-12-11):**

- **Read** the full diff on top of `7c73ef5`: 24 changed files and 7 new test files.
- **Re-ran** every first-pass probe, plus the new edge cases quoted in [N1–N10](#new-findings-second-pass). They run through the real functions and `TestClient`, with throwaway databases and the mock provider.
- **Built** an old-format database with the first-pass code and migrated it with the new code.
- **Ran the app** on port 5173 (the new origin guard rejects other ports). I checked the review flow, the Reset dialog and the tabs by keyboard, drag-and-drop, the charts and Q&A focus, at 1440×900 and 375×812.
- **Ran the mock evals,** then restored `evals/latest_report.md`.
- **Did not touch:** `data/lablens.db` and `.env`.
- **Same limits as before:** no screen reader, axe, live provider or load test.

**Third pass (2026-12-11):**

- **Found the changes by file time.** Everything is still uncommitted, so I took the files changed after the second pass was written: 22 files, including one new test file.
- **Read** the changed code: verifier, interval parser, Q&A check, config, API guard, providers, storage, mock brief, and the frontend files.
- **Re-ran** every N1–N10 probe, plus new edge cases:
  - swaps between tests that share a word;
  - ranges printed in another unit;
  - human range edits through `apply_human_override`;
  - refusal wording variants;
  - deleting a report, and the restore that should follow;
  - retention of uncommitted stages.
- **Ran the app** on port 5173 with the mock provider and a throwaway database. I checked the Reset and Delete dialogs by keyboard, the delete flow, the chart tooltip, the scale cue, and 375 px.
- **Ran** the test suite (72 passed), `tsc -b`, `vite build` and the mock evals, then restored `evals/latest_report.md`.
- **Did not touch:** `data/lablens.db` (its file time is unchanged) and `.env`. The temporary scripts and databases were deleted.
- **Same limits as before.**

**Fourth pass (2026-12-11):**

- **Fixed** N11 and N12 myself, at the owner's request. I changed three backend files and added one test file. I changed no existing test and no frontend file.
- **Probed** each swap and unit case before writing the tests, plus the controls that must stay approved, the T3 pick-the-assay flow, and the human edit and clear flow.
- **Ran** `pytest` (105 passed) and the mock evals (12/12, then restored `evals/latest_report.md`). I also staged every fixture and ran load-all twice on a throwaway database, and compared the counts with the third pass.
- **Did not touch:** `data/lablens.db` (its file time is unchanged) and `.env`. The temporary scripts and databases were deleted.
- **Not an independent check:** the same person wrote and checked this fix. The team should review the diff.
