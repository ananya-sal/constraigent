CLAUDE.md (extensive builder spec)

## Overview

You are building a Teams 1:1 meeting assistant that captures org constraints in a privacy-preserving way, produces deterministic scoring, aggregates by org pyramid tag/subtag, and generates insight summaries per tag/subtag from redacted evidence.

**Core design choice (Option A):**

* The bot **listens for the full call in an ephemeral buffer**.
* **Nothing is stored** unless the organizer approves after the meeting.
* Stored data is **segments and evidence** relevant to constraints, not the entire conversation.

This system will be used long-term and rolled out throughout the organization.

---

## Goals

1. Capture **all identified constraints** from HR/line manager 1:1 meetings (Teams).
2. Store constraints as structured records with:

   * **Evidence quote (redacted)** + timecode anchor
   * Reported constraint vs observed symptom vs hypothesised root cause
   * Misdiagnosis flag (Y/N/Unsure)
   * Org pyramid **tag + subtag**
   * Business tags: subsidiary, group, seniority
   * Deterministic scoring inputs and computed outputs
3. Produce an analytics dashboard showing:

   * counts and totals by tag/subtag
   * total person-hours (and optional $ impact)
   * top constraints driving each subtag
4. Provide an LLM insights layer per tag/subtag that summarizes patterns **without hallucination**.
5. Provide in-call prompting scaffolding to help line managers collect the missing structured inputs.

---

## Non-goals (V0)

* Not supporting non-Teams calls.
* Not supporting group calls (only 1:1).
* Not posting summaries to Slack (Slack intake can be later).
* Not doing fully automated “root cause truth”; only hypothesis fields.

---

## Terminology

* **Occurrence**: a constraint mention tied to one employee session with evidence quote(s).
* **CanonicalConstraint**: a deduped theme grouping multiple occurrences across people/sessions.
* **Rollups**: aggregated metrics by (PyramidTag, PyramidSubtag) and other slices.

---

## Controlled vocabularies (MUST be enforced)

### Business tags (enums)

**Subsidiary**

* `AVC`
* `Draftable`
* `Pathfindr`
* `Affinda Platform`

**Group**

* `Product`
* `Software/Eng`
* `Sales`
* `Marketing`
* `External Advisory`
* `Internal expert advisory`

**Seniority**

* `IC`
* `Team Leader` (1–5 under management)
* `Business Leader` (5+ under management)

### Org Constraints Pyramid taxonomy

Each constraint has exactly:

* 1 `pyramid_tag`
* 1 `pyramid_subtag` (must be valid for that tag)

**PyramidTag → Subtags**

1. `Strategy`

* `Priorities`
* `Clarity`
* `RoadmapAlignment`

2. `Governance`

* `DecisionRights`
* `ApprovalLatency`
* `AccountabilityEscalation`

3. `Structure`

* `OwnershipGapsOverlap`
* `SilosCollaboration`
* `CoordinationOverhead`

4. `Capability`

* `SkillsGap`
* `RoleClarity`
* `EnablementDocs`

5. `Capacity`

* `WorkloadLoad`
* `FocusInterruptions`
* `Sustainability`

6. `WaysOfWorking`

* `PlanningCadence`
* `Handoffs`
* `InterTeamCoordination`
* `ReworkQualityLoops`

7. `Systems`

* `ToolFitAdoption`
* `AutomationManualWork`
* `ReliabilityAccessData`

8. `Policy`

* `ComplianceOverhead`
* `PolicyAmbiguity`
* `GuardrailDesign`

---

## Privacy model (MUST)

### Buffer mode contract

* Bot listens and transcribes **in-memory only** during the meeting.
* **No durable writes** of raw audio/transcript occur until organizer approval after meeting.
* **No raw content** is permitted in application logs, telemetry, tracing, or crash dumps.
* If no approval is granted, buffered data is destroyed.

### Identity separation

* Store identity mapping (names/emails) in a restricted table accessible only to HR admins.
* Analytics and exports MUST NOT contain names; only business tags (subsidiary/group/seniority).

### Redaction requirement

* All evidence quotes and any transcript used downstream for LLM analysis must be **PII redacted**.

---

## System architecture

### Services / modules

1. **Auth + RBAC**

* Allowlist organizers (HR Head + 1–2 initially)
* HR-only access to dashboard and exports
* Audit logs for all approvals, views, and exports

2. **Calendar & Meeting Orchestrator (Microsoft Graph)**

* Ingest meetings created by allowlisted organizers
* Enforce 1:1 eligibility
* Fetch meeting join URL and attendee identities
* Link meeting to EmployeeTagProfile

3. **Teams Bot Runtime**

* Join meeting
* Capture audio streams per participant
* Provide chat UX post-meeting (review package)

4. **Ephemeral Buffer Service**

* In-memory ring buffer for audio + transcript tokens
* Destroys buffer on meeting end
* Provides interfaces to extract candidate segments and quotes for review package

5. **Constraint Candidate Extractor (LLM or parser)**

* From redacted transcript (in review stage), identify all constraint candidates
* Output structured candidate objects (reported/symptom/hypothesis/tag suggestions)

6. **Quote Suggestion Engine**

* Produces multiple candidate evidence quotes per constraint candidate, timecoded
* Ranks by “constraint-likelihood”
* Must avoid PII (use redacted transcript input)

7. **Review Package Generator**

* Post-meeting UI/DM with:

  * constraint candidates list
  * suggested segments for each candidate
  * suggested quotes for each candidate
  * checkboxes and selectors
  * “scroll-to-accept” gating

8. **Persistence + Redaction Pipeline**

* Persist only organizer-approved segments
* Store raw transcript (restricted) and redacted transcript (analysis store)
* Persist selected redacted evidence quotes + timecodes

9. **Deterministic Scoring Engine**

* Computes person-hours, optional $ impact, and priority score
* Applies deterministic defaults and records estimate confidence

10. **Canonicalization Engine**

* Clusters occurrences into canonical constraints
* Allows HR merge/split (audited)
* Computes canonical totals and confidence level deterministically

11. **Analytics Store + Dashboard**

* Query by tag/subtag, subsidiary, group, seniority
* Rollups and Top constraints per slice
* CSV exports

12. **LLM Insights Generator**

* For each (tag, subtag), synthesize insights from redacted evidence
* Must follow strict input/output contract

---

## End-to-end pipeline (strict stages)

### Stage 0: Pre-meeting tagging

Organizer assigns employee tags for the meeting participant:

* subsidiary (required)
* group (required)
* seniority (required)

### Stage 1: Meeting run (buffer mode)

* Bot joins 1:1 Teams call
* Captures transcript in ephemeral buffer
* Runs **in-call prompting** (see below) to help manager collect scoring inputs and artifacts

### Stage 2: Post-meeting Review Package (approval gate)

Organizer sees:

* Constraint candidates (all identified)
* Suggested segments per candidate (optional but recommended)
* Suggested evidence quotes per candidate
* Structured input fields (time lost, frequency, urgency flags, importance multiplier, artifact links)
* Scroll-to-accept enabled approve button

Organizer actions:

* Select which candidates are real constraints
* Select the segment(s) to store for each candidate
* Select at least 1 evidence quote per selected constraint candidate
* Confirm/adjust scoring inputs
* Approve or discard

**HARD GATE:** No persistence until approval.

### Stage 3: Persistence + redaction

Only approved segments are persisted.

* Store raw transcript (restricted)
* Create redacted transcript
* Persist redacted evidence quotes + anchors

### Stage 4: Occurrence creation (quote-gated)

For each selected constraint:

* Create a **ConstraintOccurrence** record with required fields
* Compute deterministic score fields (occurrence level)

### Stage 5: Canonicalization (dedupe)

Group occurrences into canonical constraints.

* HR can review merges/splits (optional early, needed as volume grows)

### Stage 6: Confidence derivation (canonical level)

Compute confidence and multiplier deterministically from:

* R = unique reporters across occurrences
* A = artifact count across occurrences

### Stage 7: Rollups and dashboard metrics

Aggregate canonical constraints by:

* pyramid tag/subtag
* subsidiary, group, seniority

### Stage 8: LLM Insights per tag/subtag

Within each (tag, subtag):

* feed redacted evidence quotes + structured counts
* generate a narrative insights summary

---

## Data schema (authoritative)

### 1) PersonIdentity (restricted)

* `person_id` (uuid)
* `display_name` (string)
* `email` (string)
* `created_at`, `updated_at`

### 2) EmployeeTagProfile (restricted, but analytics-safe fields used without name)

* `person_id` (uuid)
* `subsidiary` (enum)
* `group` (enum)
* `seniority` (enum)
* `active` (bool)
* `effective_from` (date)

### 3) Meeting

* `meeting_id` (string, Graph/Teams id)
* `organizer_person_id` (uuid)
* `employee_person_id` (uuid)
* `start_time`, `end_time`
* `eligibility_status` (Eligible/Ineligible)
* `ineligibility_reason` (string)
* `approval_status` (Pending/Approved/Discarded/Expired)
* `approved_at` (timestamp nullable)
* `audit_log_ref` (uri)

### 4) ApprovedSegment

* `segment_id` (uuid)
* `meeting_id` (string)
* `start_timecode_sec`, `end_timecode_sec`
* `raw_transcript_ref` (restricted uri)
* `redacted_transcript_ref` (analysis uri)

### 5) ConstraintOccurrence (core)

Required fields:

* identifiers:

  * `occurrence_id`, `meeting_id`, `segment_id`
  * `timecode_start_sec`, `timecode_end_sec`
* business tags:

  * `subsidiary`, `group`, `seniority`
* pyramid:

  * `pyramid_tag`, `pyramid_subtag`
* evidence:

  * `evidence_quote_redacted` (required)
  * `evidence_quote_timecode_sec` (required)
* structured meaning:

  * `reported_constraint` (required)
  * `observed_symptom` (required)
  * `hypothesised_root_cause` (required but explicitly labeled “hypothesis”)
  * `misdiagnosis` (Y/N/Unsure)
* scoring inputs (required but may be Unknown defaults):

  * `time_lost_band` (15m/1h/HalfDay/FullDayPlus/Unknown)
  * `frequency_band` (Monthly/Weekly/SeveralPerWeek/Daily/Unknown)
  * `urgency_flags` (set)
  * `importance_multiplier` (float, default 1.0)
  * `estimate_confidence` (Low/Med/High)  ← NEW
* artifacts:

  * `artifact_links[]` (Notion/Zendesk/Other)
* computed (deterministic):

  * `occurrence_hours_lost`
  * `occurrence_priority_score`
* timestamps:

  * `created_at`

### 6) CanonicalConstraint

* `canonical_id`
* `title`
* `pyramid_tag`, `pyramid_subtag`
* `occurrence_ids[]`
* derived counts:

  * `unique_reporter_count` (R)
  * `artifact_count` (A)
* confidence:

  * `confidence_level` (Unconfirmed/Confirmed/MultiSourceConfirmed)
  * `confidence_multiplier` (0.7/1.0/1.2)
* totals:

  * `total_hours_lost` (sum of occurrence_hours_lost)
  * `base_priority_score` (sum of occurrence_priority_score)
  * `canonical_priority_score` = base_priority_score * confidence_multiplier
* evidence:

  * `top_evidence_quotes[]`
* trends:

  * `week_over_week_delta` (numeric)
  * `trend_label` (Up/Down/Flat)
* timestamps:

  * `updated_at`

### 7) RollupMetrics (materialized view or computed on the fly)

Dimensions:

* `pyramid_tag`, `pyramid_subtag`
* optional slice dims: subsidiary, group, seniority, time_window

Measures:

* `rollup_total_hours`
* `rollup_total_base_priority`
* `rollup_total_priority` (includes canonical confidence multipliers)
* `rollup_unique_people_affected` (dedupe across occurrences in window)
* `rollup_constraint_count` (# canonicals)
* `top_canonical_constraints[]`

---

## Deterministic scoring engine (authoritative)

### Band tables

**TimeLostBand → hours**

* 15m = 0.25
* 1h = 1
* HalfDay = 4
* FullDayPlus = 8
* Unknown = 1 (default) AND estimate_confidence=Low

**FrequencyBand → monthly multiplier**

* Monthly = 1
* Weekly = 4
* SeveralPerWeek = 12
* Daily = 20
* Unknown = 4 (default) AND estimate_confidence=Low

**UrgencyFlag multipliers (use max)**

* DeliveryBlocked = 1.5
* MilestoneRisk = 1.7
* CustomerChurnRisk = 1.8
* SecurityComplianceRisk = 2.0
* None = 1.0

**ImportanceMultiplier**

* default 1.0 (optionally configurable to 1.2/1.5)

### Occurrence computations

* `occurrence_hours_lost = time_hours * frequency_multiplier * 1`
* `occurrence_priority_score = occurrence_hours_lost * urgency_multiplier * importance_multiplier`

> DO NOT multiply by people at canonical level; people effect is captured by summing occurrences.

### Canonical confidence derivation (available from day 1)

Let:

* R = unique employees reporting this canonical constraint
* A = artifact count linked to this canonical constraint

Rules:

* Unconfirmed if R < 2 AND A = 0
* Confirmed if (R ≥ 2) OR (R = 1 AND A ≥ 1)
* MultiSourceConfirmed if (R ≥ 3) OR (R ≥ 2 AND A ≥ 1) OR (A ≥ 2)

Multipliers:

* Unconfirmed = 0.7
* Confirmed = 1.0
* MultiSourceConfirmed = 1.2

Canonical score:

* `canonical_priority_score = base_priority_score * confidence_multiplier`

Rollups sum canonical_priority_score.

---

## Quote suggestion + constraint extraction behavior (LLM contract)

### Input to extractor

* redacted transcript text for approved segments
* meeting tags (subsidiary/group/seniority)
* pyramid tag/subtag dictionary
* optionally: structured manager-captured fields from in-call prompting

### Output from extractor (per candidate constraint)

* evidence quote candidates (timecoded)
* reported_constraint (short)
* observed_symptom (objective)
* hypothesised_root_cause (explicitly a hypothesis)
* misdiagnosis suggestion (Y/N/Unsure)
* pyramid tag + subtag suggestion
* suggested scoring inputs (time/freq/urgency) as suggestions only

### Hard rules

* Must not invent external facts.
* Must only refer to content in the transcript.
* Must keep hypotheses labeled as hypotheses.

---

## LLM Insights layer (per tag/subtag) — strict anti-hallucination contract

### Inputs

For a given (pyramid_tag, pyramid_subtag) and time window:

* redacted evidence quotes grouped by canonical constraint
* structured measures:

  * unique_reporter_count per canonical
  * totals: hours, base score, canonical score
  * distribution of urgency flags
  * distribution of time/frequency bands
* Optional: representative “top 10 quotes” per canonical (already redacted)

### Outputs (must be bounded)

* “What people are experiencing” (themes)
* “Common variations / disagreements” (if present)
* “What it tends to affect” (milestones vs delivery vs churn vs compliance) using structured counts
* “Representative evidence” (short quotes)
* “Open questions” (what data is missing)

### Hard rules

* Must not create new causes; only summarize hypotheses that appear in the data.
* Must not output PII.
* Must not state certainty if the underlying canonical confidence is Unconfirmed; should say “reports suggest…”

---

## In-call manager prompting scaffolding (must be implemented)

### Goal

When a constraint is detected live, nudge the manager to ask follow-up questions that yield structured scoring inputs and artifacts.

### Trigger detection (conservative)

* detect phrases like: “blocked,” “waiting,” “approval,” “handoff,” “unclear,” “can’t,” “rework,” “tool doesn’t,” “process”
* require at least 1 “blocker” term + 1 “impact” term (delay, risk, can’t ship)
* cooldown: once per 3–5 minutes maximum
* never prompt repeatedly on the same theme within a short window

### Prompt content (manager-only)

When triggered, send a private prompt with quick-capture buttons:

1. **Ask for example**

* “Can you give a concrete recent example?”

2. **Time lost band**

* Buttons: 15m / 1h / 0.5 day / 1 day+ / Unknown

3. **Frequency**

* Buttons: Monthly / Weekly / Several per week / Daily / Unknown

4. **Urgency flags**

* Checkboxes:

  * Delivery blocked
  * Milestone risk
  * Churn risk
  * Security/compliance risk
  * None/unsure

5. **Evidence link**

* “Any evidence link? (Notion page / Zendesk signal / other)”

### Capturing these inputs

* All inputs are stored only in the ephemeral buffer and attached to the review package as “suggested metadata.”
* Organizer confirms/edits during review package approval.
* If manager provided nothing, defaults apply deterministically with estimate_confidence=Low.

---

## Dashboard requirements (V1 minimum)

Dashboard must support:

* Filters:

  * time window
  * pyramid tag/subtag
  * subsidiary, group, seniority
  * confidence level
* Views:

  1. Rollup table by tag/subtag:

     * total hours
     * total priority
     * unique people affected
     * # canonicals
  2. Top canonical constraints for selected subtag
  3. Drilldown: evidence quotes + occurrence examples (redacted)

Exports:

* Occurrences CSV (no names)
* Canonical constraints CSV
* Rollups CSV

---

## Watch-outs and how to prevent failures

### Privacy leaks

* Ensure no raw content hits logs/telemetry.
* Redact before any LLM processing used for summaries.
* Keep identity mapping separate and locked down.

### Over-capture

* Persist only approved segments and quotes, not whole meetings.
* Quote-gate occurrences: no quote, no occurrence.

### Misattribution

* Because it’s 1:1 separate devices, attribution should map reliably.
* If Teams metadata is ambiguous, fall back to “Speaker A/B” and avoid mapping to identity.

### LLM drift

* Controlled vocab must be enforced at write-time.
* Scoring is deterministic and must never be generated by the LLM.

### Gaming the scoring

* Defaults + estimate_confidence flags + periodic calibration.
* Show score components in dashboard so outliers are visible.

---

## Acceptance criteria (testable)

1. No durable storage occurs without explicit organizer approval (verified by audit logs).
2. Every stored occurrence has:

   * pyramid tag + subtag
   * evidence quote + timecode
   * reported/symptom/hypothesis fields
   * deterministic score outputs
3. Canonical confidence levels follow the deterministic rules exactly.
4. Rollups by tag/subtag match the sum of canonical scores (verified).
5. LLM insights output contains no PII and references only provided evidence/metrics.

---

## Rollout plan

* **V0:** pipeline spine + occurrences + deterministic scoring + basic exports + manager prompting.
* **V1:** canonicalization, confidence multipliers, dashboard rollups, LLM insights per subtag.
* **Later:** Slack DM intake, in-room device capture, more robust clustering.

---

## Implementation checklist (what to build first)

1. Meeting eligibility + tagging UI
2. Teams bot join + buffer transcript
3. Review package (scroll-to-accept) + segment/quote selection
4. Redaction pipeline
5. Occurrence creation + deterministic scoring engine
6. Canonicalization + confidence computation
7. Rollups + dashboard
8. LLM insights generator per tag/subtag
9. In-call prompting scaffolding + capture

-