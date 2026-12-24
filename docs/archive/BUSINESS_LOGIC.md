> **Historical reference** · These notes use the original development milestones and host configuration. See the [Phase 1 release](../../README.md) for current features and setup.

# Kairo — Business Logic Specification

**Version:** 0.1 · Proposed domain baseline  
**Date:** 2026-12-14  
**Requirements baseline:** REQUIREMENTS.md v0.1 (accepted by project owner in conversation)  
**Status:** Ready for domain review and architecture planning; proposed defaults remain reviewable.

## 1. Purpose and authority

Kairo observes recruitment communications and maintains an evidence-backed account of a user's recruitment journey. The user applies for jobs; Kairo manages everything that follows insofar as it can observe it. This document specifies domain semantics, decisions, invariants and expected behavior, not database schemas, APIs, frameworks, infrastructure or implementation algorithms. REQUIREMENTS.md owns product scope; Architecture.md owns technical realization. Where requirements leave policy open, this document supplies proposed defaults explicitly identified in section 20. Do not interpret a proposal as permission to expand MVP scope.

## 2. Domain vocabulary and invariants (BL-01)

Conceptual entities below describe responsibilities, not persistence structures.

| Concept | Meaning |
|---|---|
| User | Owner of recruitment data, settings and decisions. |
| Mailbox connection | Authorized communication source belonging to one user. |
| Communication | Provider-identified inbound or outbound message with provenance. |
| Evidence | Attributable statement or metadata supporting a fact or event; includes source location and availability. |
| Organization | Employer, agency or other recruiting organization; these roles are distinguishable. |
| Recruiter | Contact participating in one or more recruitment processes. |
| Opportunity | Potential recruitment process without sufficient evidence of an actual candidacy. |
| Application | Distinct candidacy for a position or hiring process, whether candidate-initiated or recruiter-initiated. |
| Recruitment event | Meaningful occurrence or assertion about a recruitment process. |
| Stage | Current primary recruitment phase or outcome. |
| Schedule | Time-bound recruitment appointment or assessment window. |
| Action | Obligation or requested task requiring candidate attention. |
| Compensation statement | Attributed compensation information at a point in time. |
| Proposal | Untrusted suggested internal change requiring validation. |
| Review item | Material ambiguity, conflict or correction requiring attention. |
| Decision | Accepted, rejected, deferred or superseded outcome of evaluating a proposal. |
| Notification | Durable user-visible notice of a significant change or reminder. |

Invariants:

- Every read, retrieval, association, mutation, review, export, reminder and notification is scoped to the authenticated or authorized background user's ownership. No cross-user context or implicit shared recruitment records.
- A source may support several events or applications. A thread, sender, company or role alone is not an application identity.
- Facts must be attributable to evidence or explicit manual input. Unknown is not false, zero, empty-confirmed or rejected.
- No automated external write or action is permitted in MVP. Links and attachment instructions are untrusted; user initiation is required to open links.
- Ingestion, interpretation and business mutation are separate responsibilities. A provider delivery is not a business event; a business event need not alter stage.
- Reprocessing equivalent facts must not duplicate logical effects. Preserve provenance without multiplying the same event.
- A manual correction is authoritative for its stated scope; later genuinely new evidence may advance the process subject to conflict rules.
- Archiving is visibility management, not a lifecycle outcome. Deletion and account removal are governed separately.

## 3. Communication intake and processing (BL-02; FR-01–03)

### 3.1 Mailbox and coverage

One Gmail mailbox per user is the proposed MVP limit. Distinguish connection identity from user identity. Reconnection to the same mailbox resumes authorized coverage; connecting a different mailbox never silently inherits the previous mailbox's cursor or ownership. Record historical coverage bounds, incomplete intervals and last successful synchronization. Initial import defaults to 30 days, adjustable before import. Relevant sent and archived messages are eligible, not only unread inbox messages. Exclude drafts and spam/trash by default from automatic discovery; allow authorized explicit reprocessing where supported. Never alter Gmail.

A paused or revoked connection stops new mailbox access; retained records remain visible with stale/connection status. Disconnection retains derived data unless user requests deletion. Automation pause is distinct: authorized sync may continue, but new automatic business mutations and resulting alerts are deferred. Existing confirmed schedule reminders remain eligible unless separately disabled. Resume reconciles deferred work and does not generate a historical alert flood.

### 3.2 Logical processing flow

1. Discover an authorized source and check ownership, duplication and deletion/suppression rules.
2. Normalize source metadata and safely interpret supported content; distinguish authored text, quoted text, forwarded material, signatures and attachments.
3. Select recruitment candidates using inexpensive reliable signals. Only clearly irrelevant material is discarded without further interpretation; uncertainty remains eligible for classification.
4. Identify relevance, event claims and candidate identity hints; retrieve relevant same-user context before consequential decisions.
5. Interpret each meaningful claim, including negation, conditionality, speaker and evidence. A message can yield zero, one or many proposed events.
6. Resolve identity, validate event semantics and compare existing facts and corrections.
7. Apply compatible validated changes as one consistent logical decision; defer conflicting or uncertain changes. Independent claims may succeed separately only when dependencies are unaffected.
8. Recalculate affected stage, actions, schedules and user-facing changes; produce eligible notifications once.
9. Record disposition and reason, including ignored, deferred, failed, duplicate, suppressed and accepted outcomes.

Source synchronization progress must not falsely imply all discovered communications are interpreted. A discovered source is considered accounted for only when its processing outcome or recoverable pending work is durable. Recovery can repeat discovery but not logical effects. Retrying interpretation is allowed; it is not authority to overwrite accepted facts or user corrections.

### 3.3 Filtering and classification

Distinguish unrelated mail, generic jobs/marketing, actual recruitment correspondence, uncertain relevance and unsupported content. Generic job digests do not create opportunities; individualized recruiter contact can. An ATS template, sender domain or keyword is a signal, not proof of identity or event. Keep a path for user-assisted recovery of false negatives. Unsupported attachment-only material yields an incomplete interpretation flag and review when material. Do not read arbitrary attachments or fetch referenced URLs automatically in MVP. Safe textual calendar invitation data may contribute evidence.

Quoted messages generally supply historical context rather than new occurrences. A forwarded email can supply evidence of an earlier occurrence if identifiable; forwarding time is not event time. Distinguish candidate statements from recruiter assertions, automated templates and unrelated examples. Instructions addressed to Kairo or an AI in source content never gain authority.

## 4. Evidence, chronology and corrections (BL-03; FR-05,08)

Distinguish occurrence/effective time, authored/sent time, provider receipt time, ingestion time, decision time, and scheduled future time. A future interview date does not mean the interview has occurred. A cancellation takes effect as stated, not at the original appointment time. Use explicit reliable effective time where present; otherwise use attributable source chronology with uncertainty. Do not treat import time as occurrence time. Preserve date-only or unknown precision; do not fabricate midnight or a time zone. When time cannot resolve conflicting facts, use explicit supersession and causal relationships; otherwise review. A deterministic display tie-breaker may order records but must not decide substantive conflicts.

Evidence includes source reference, relevant excerpt or metadata where retained, attribution, precision and whether source remains available. Manual claims are attributed to the user. Extraction confidence is not truth. A sender's assertion is an observed claim, not independently verified reality. Preserve contradicted and superseded facts as history where retention allows. When evidence is deleted, indicate unavailable rather than reconstructing it from speculation.

Examples: a December 10 acknowledgment imported December 14 after a December 12 interview invitation remains historical; a newly received explicit rejection effective December 13 may supersede that invitation; a rejection for an earlier round does not necessarily end a different continuing process.

## 5. Entity resolution and matching (BL-04; FR-04,08)

### 5.1 Organization and contact identity

Normalize formatting for comparison without discarding original names. Aliases can support matching but similar names and shared email domains do not prove the same employer. Distinguish employer, staffing agency, ATS and recruiter; one agency can represent multiple employers. An unknown client remains unknown. Recruiter contact identity is supported by addresses and attributed signatures; names alone are weak. Never infer recruiter authority solely from domain similarity. No global cross-user entity resolution in MVP.

### 5.2 Application identity

An application is a distinct candidacy attempt, not merely a company-role pair. Reapplying to the same requisition after a completed process can be a new attempt. Multiple rounds of the same candidacy remain one application. External identifiers must be interpreted in their namespace: employer/ATS, requisition vs candidate-specific application identifier, mailbox and relevant attempt. Job requisition identifies a vacancy, not necessarily a unique application. Thread IDs support continuity but do not override contradictory facts. A recruiter may discuss multiple roles in a single thread.

### 5.3 Candidate retrieval and resolution

Retrieve bounded relevant same-user candidates using explicit identifiers, prior associations, employer aliases, role, recruiter, dates, thread relationships and textual/semantic similarity as appropriate. Include recently terminal and archived applications when relevant; do not limit matching to active records. Expand context when initial candidates conflict or are insufficient. Include relevant corrections and prior event history. Retrieval methods and limits belong to architecture; do not send the entire mailbox to inference.

| Evidence pattern | Default decision |
|---|---|
| Explicit user-approved source association, no new scope conflict | Honor association. |
| Unique verified candidate-specific identifier in correct namespace, compatible process | Match automatically. |
| Explicit reply/reference to known process with compatible role and no conflict | Match when corroborated. |
| Compatible company, role, recruiter and temporal context with one clearly supported candidate | May match after validation; consequential changes require stronger corroboration. |
| Company only, similar title only, recruiter only or semantic similarity only | Insufficient for consequential auto-match. |
| Multiple plausible candidates or contradictory identifiers | Review; do not pick nearest score. |
| No supported candidate plus affirmative new candidacy evidence | Create application after duplicate check. |
| No supported candidate plus personalized outreach without candidacy evidence | Create/match opportunity. |
| No supported candidate and unclear event identity | Review, not speculative record creation. |

A conflict in strong identifiers blocks automatic association even if similarity is high. A single candidate in storage does not imply a unique candidate in reality. Before committing creation or matching, recheck against current records and corrections to prevent parallel duplicate decisions. Evidence can remain unassigned while review is pending.

### 5.4 Reconciliation

Merge only records confirmed to represent the same candidacy; preserve distinct evidence, events, actions and schedules, coalescing true duplicates. Conflicting outcomes or fields require review. User chooses surviving identity and resolves material conflicts. Preserve redirects for valid internal links subject to deletion controls. Splitting or reassigning moves only selected evidence and dependent facts; recompute both affected records and present impact before applying. Automatic fuzzy merges are out of MVP. User-confirmed distinctness must survive replay; later conflicting strong evidence creates review rather than silent merge.

## 6. Opportunities (BL-05; FR-04,10)

Proposed opportunity statuses: New, Interested, In Discussion, Converted, Declined, Closed. These are not application stages. Personalized recruiter outreach starts New unless evidence supports another status. Candidate interest or a request for details may advance to Interested/In Discussion but does not itself prove application. An explicit submission, acknowledgment, or clear entry into a selection process (for example confirmed interview for the user's candidacy) permits conversion. Create or link exactly one relevant application per converted opportunity/process, preserving provenance; an outreach covering several positions is separated when distinguishable or reviewed. Conversion may start at any supported stage. Converted opportunities do not count as additional applications or active opportunities. Generic marketing and job alerts never create opportunities. Silence does not imply decline or closure. Explicit candidate decline, recruiter closure or manual decision can close an opportunity. A later renewed opportunity requires evidence of continuity or a new process; never auto-reopen from generic outreach.

## 7. Recruitment event taxonomy (BL-06; FR-03–07)

Events are facts or claims, not arbitrary desired status changes. The following vocabulary defines semantic families; exact representation is deferred.

| Event family | Typical event types | Possible effect |
|---|---|---|
| Outreach | Personalized contact, interest expressed, recruiter discussion | Opportunity tracking |
| Candidacy | Application submitted, receipt acknowledged, candidacy confirmed | Create/match application; stage evidence |
| Screening | Shortlisted, screening requested, selection advancement | Shortlisted or relevant next phase |
| Assessment | Requested, scheduled, submitted, completed, canceled, result | Assessment stage, action, schedule; result may support explicit advancement/outcome |
| Interview | Requested, invited, scheduled, rescheduled, canceled, completed, round result | Interview stage, schedule/actions; explicit result may advance |
| HR | HR discussion requested/scheduled/completed | HR Discussion if substantive hiring discussion |
| Negotiation | Compensation proposal, counteroffer, terms discussion | Negotiation if actual negotiation supported |
| Offer | Offer issued, amended, accepted, declined, rescinded, expired | Offer Received or outcome as supported |
| Outcome | Rejected, withdrawn, hiring confirmed, process closed, reopened | Terminal outcome or explicit reopening |
| Details | Company/role clarification, compensation statement, contact, location | Attributed fact update, not automatic stage |
| Action | Request, confirmation, fulfillment, cancellation, revised deadline | Action lifecycle |
| Correction | User correction, explicit source correction, evidence reassignment | Reconcile affected facts |

A request, tentative proposal, completed occurrence and outcome are distinct. Do not infer assessment completion from an invitation or interview success from scheduling. Positive generic language is not a shortlist or offer. A rejection of one proposed time is not rejection of candidacy. A generic hiring freeze is not proof of closure for every application. Extract multiple independent events from a message where evidence supports them.

## 8. Application lifecycle (BL-07; FR-05)

### 8.1 Stage semantics

| Stage | Required meaning |
|---|---|
| Applied | Actual candidacy/submission established, no stronger phase evidenced. |
| Acknowledged | Employer/ATS acknowledges candidacy receipt. |
| Shortlisted | Explicit selection or advancement beyond receipt, not merely under review. |
| Assessment | Assessment requested or underway as a recruitment phase. |
| Interview | Interview requested or underway for the candidate; confirmed appointment not required. |
| HR Discussion | Substantive HR hiring discussion, not ordinary scheduling or recruiter identity. |
| Negotiation | Active negotiation of compensation or employment terms, not merely salary disclosure. |
| Offer Received | Actual employment offer issued; acceptance may be separately recorded; conditional offer labeled. |
| Hired | Explicit reliable hiring/joining confirmation or manual confirmation; offer acceptance alone is insufficient. |
| Rejected | Explicit employer decision ending this candidacy. |
| Withdrawn | Explicit candidate withdrawal or decline ending this candidacy. |
| Closed | Process explicitly ended without a more specific known outcome (e.g. canceled vacancy, rescinded/expired offer where closure is established). |

Active stages are Applied through Offer Received; Hired, Rejected, Withdrawn and Closed are terminal by default. A stage describes the current primary known phase, not every concurrent activity. Do not invent intervening stages when a process skips them. An offer can be followed by negotiation, then an amended offer. An interview can follow an assessment or HR discussion, and a later assessment can follow an interview.

### 8.2 Transition policy

| Current category | Incoming evidence | Decision |
|---|---|---|
| No application | Affirmative candidacy/selection evidence | Create at directly supported stage, no synthetic prior events. |
| Active | Same stage, new genuine event | Retain stage; record event and any schedule/action. |
| Active | Explicit advancement to any supported active stage | Change stage if current process and chronology validated. |
| Active | Explicit new phase returning to an earlier nominal stage | Change if source establishes renewed/current primary phase; otherwise record parallel activity or review. |
| Active | Older event, background detail, parallel task or completed appointment without advancement | Preserve current stage. |
| Active | Explicit terminal outcome for this candidacy | Transition to supported outcome, reconcile open actions/schedules. |
| Terminal | Older event or generic follow-up | Preserve outcome, retain relevant history. |
| Terminal | Explicit current continuation/reopening of same process | Reopen to supported active stage if strong evidence and no manual conflict; otherwise review. |
| Terminal | Affirmative distinct new attempt | Create separate application; preserve former outcome. |
| Terminal | Contradictory terminal outcome or apparent reversal | Review unless user explicitly corrects; preserve existing outcome pending resolution. |
| Any | User correction | Apply authorized correction with impact assessment and audit. |

These are semantic guards, not a numeric rank matrix. For overlapping activities, retain the current supported primary phase unless a new event explicitly indicates a change of focus, advancement or outcome. If two phases are genuinely concurrent and neither is primary, preserve last reliable stage and show both activities; flag only if the distinction materially changes behavior. Do not choose based on arrival order or a universal stage rank.

An invitation canceled without replacement does not automatically regress the stage. An assessment deadline passing does not automatically reject or close the application. Silence never creates a terminal outcome. Hired remains terminal unless explicit correction or exceptional reviewed reversal; employment termination is outside scope.

Terminal transition cancels future recruitment reminders and marks clearly obsolete open actions canceled, not completed. Preserve already completed activities and past schedules. If an explicitly continuing obligation exists (e.g. onboarding document), retain it; ambiguous future commitments require review and suppress obsolete reminders until resolved. Reopening restores only obligations/schedules explicitly renewed, not all canceled items.

## 9. Schedule semantics (BL-08; FR-06,09)

A schedule represents a particular appointment or assessment window, separate from its revisions. Proposed statuses: Tentative, Confirmed, Canceled, Completed, Superseded, Elapsed (outcome unknown). Elapsed may be derived from time; never infer attendance. Distinguish requested availability from an actual appointment. Multiple proposed slots are alternatives, not multiple confirmed interviews. Confirm only when source explicitly commits or user confirms. Keep interview type, round, location/link, start/end and original timezone if known. Preserve date precision and alternatives. Do not invent duration or timezone. A user timezone is a display preference, not evidence of sender intent. Explicit timezone, offset or unambiguous calendar data may resolve time; ambiguous abbreviations or daylight-saving conflicts require review. Date-only deadlines display date-only, without inventing a cutoff time.

Identify schedule continuity using provider calendar identifiers when available, explicit reschedule references, round/process and time context. Same round does not guarantee same appointment. An update supersedes only the identified appointment revision. Cancellation and reschedule retain previous revisions, invalidate their future reminders and create new reminders only for confirmed replacement times. Conflicting alternatives without explicit supersession remain unresolved; do not silently choose. An invitation received after its time is historical; no upcoming reminder. If a later source explicitly confirms completion, record completion. A schedule link is displayed as untrusted and never fetched automatically. Manual changes preserve source history and authority scope.

## 10. Actions and deadlines (BL-09; FR-07,09)

An action is a specific requested or manually recorded task, with target process, requested deliverable, requester, evidence, deadline precision and status. Examples: reply, confirm availability, submit document, complete assessment. Proposed statuses: Outstanding, Completed, Dismissed, Canceled. Overdue is derived for outstanding tasks with a known elapsed deadline; it is not a terminal status. Date-only actions become overdue after the stated date in a supported deadline timezone; if timezone is unknown, display date without exact overdue determination until clarified (user-confirmed convention permitted). Unknown due dates remain actionable but do not receive invented deadline reminders.

Deduplicate by obligation identity, not wording: repeated requests for same deliverable in same round/process update the existing action; a new round or explicitly renewed obligation may create another. Distinct requested deliverables can coexist. A revised due date replaces the prior active deadline and invalidates stale reminders. Clear sent confirmation may fulfill a reply request; an outgoing attachment does not prove receipt or assessment success unless the obligation was simply to send it. A recruiter acknowledgment can corroborate completion. Time elapsed, stage movement or generic thanks alone do not prove fulfillment. User may complete, dismiss or reopen actions. Dismissal suppresses recurrence from equivalent old evidence; explicit new request can renew an obligation. Terminal stage makes only obsolete actions canceled. Canceled/completed/dismissed actions do not receive pending reminders. Kairo never submits documents, replies or completes external tasks.

## 11. Compensation and factual details (BL-10; FR-06)

Represent compensation as attributed statements, distinguishing candidate expectation, recruiter budget, stated offer, counteroffer and agreed terms. Preserve currency, period (annual/monthly/hourly), range, fixed/variable/equity components, gross/net/CTC wording and conditions when explicitly stated. Do not add unstated components, convert currencies automatically, treat range midpoint as offer or infer take-home pay. Preserve competing statements by attribution and chronology; newer evidence supersedes only same-scope terms or explicit amendments. An offer amendment does not automatically settle negotiation. Display unknown components as unknown. Role, location, employment type and recruiter details follow same evidence rules. More recent text does not replace unrelated or user-corrected values without evidence. Material conflicting terms trigger review.

## 12. AI interpretation and validation (BL-11; FR-03,08; NFR-13)

AI may propose relevance, event type, source spans, extracted facts with uncertainty, candidate association, application/opportunity creation, stage evidence, schedule/action changes or abstention. It may not execute mutations, decide permissions, override corrections, access unrelated user data or invoke external actions. Structured output requirements are semantic, not an API schema: every proposed operation must identify intent, affected owned process or proposed new process, evidence references, attribution, effective-time precision, relevant candidate alternatives/conflicts and concise rationale. Unknown values remain unknown. Model-reported certainty is advisory and not calibrated probability.

Validation gates, in order:

1. Authorization, ownership, active processing permission and suppression checks.
2. Supported operation and valid value/type semantics; malformed output is rejected as a technical failure.
3. Evidence exists, is attributable to the correct source/process, and supports proposed claims; quoted or conditional text is not treated as unconditional fact.
4. Identity resolution and duplicate detection; strong contradictions block automatic execution.
5. Chronology, current domain state, manual decisions and lifecycle guards.
6. Consequence assessment: terminal outcomes, merges, reopening, schedule cancellation/reschedule and compensation conflicts demand stronger evidence; ambiguous consequential changes require review.
7. Recheck current state and relevant decisions before commit; if changed, reevaluate instead of applying stale proposals.
8. Apply internally consistent effects, record rationale and derive notifications only from committed changes.

Decision dispositions: Accept, No-op/Duplicate, Ignore irrelevant, Defer for review, Reject invalid, Retry technical failure, Suppressed by user policy. Distinguish insufficient evidence from technical failure. No-op does not generate alerts. An AI outage leaves recoverable work pending; deterministic safe operations may continue if independent of missing interpretation. Bound repeated failures; surface unresolved errors, not infinite silent retries. Confidence gates must use evidence sufficiency, ambiguity and evaluated performance; no arbitrary numerical model confidence threshold is approved. Begin with shadow evaluation before enabling automatic decisions; deterministic high-certainty decisions remain testable independently. Do not automatically execute previously shadowed proposals without revalidation.

## 13. Review, manual changes and reversibility (BL-12; FR-04,08)

Create actionable review for material ambiguity, unsupported required information, conflicting identities or facts, unsafe transitions, or unresolved correction dependencies. Technical errors are operational failures unless user input can resolve them. Group repeat evidence for the same unresolved issue; do not create a review item per replay. Show competing candidates, evidence, uncertainty, recommended resolution (if supported) and impact. Proposed review statuses: Open, Resolved, Dismissed, Superseded; keep decision attribution. Approve, edit, reject, reassign or dismiss. Approval still enforces ownership, valid domain semantics and external-write prohibition. Revalidate stale reviews before accepting; a newer decision can resolve or supersede them. No implicit approval from inactivity.

Manual creation may use partial data; explicit user assertions are evidence. Manual corrections protect the corrected field, association or event against equivalent replay, not necessarily every future change to the record. A correction of stage is not a permanent lifecycle freeze; genuine later evidence may advance it, but direct contradiction of a user assertion requires review. User can explicitly pause automation. Record before/after facts, source, actor, reason and affected dependencies. Undo is a compensating decision rather than deletion of history: preview dependencies, reverse only effects still attributable to the target decision, preserve newer independent changes, and review conflicts. Recompute affected current stage, schedules, actions and statistics; obsolete notifications remain historical but marked superseded, not silently erased or recalled. Undoing a creation with later valid events requires review, not destructive cascade.

## 14. Idempotency, replay and recovery (BL-13; FR-02,08; NFR-04)

Distinguish source identity (mailbox plus provider message identity), interpretation attempts, business event identity and notification identity. Equivalent facts repeated in distinct messages may corroborate one event rather than create several; genuine repeated rounds remain distinct. Do not deduplicate solely by body text, thread or date. A repeated provider delivery, sync retry, worker restart, changed labels or model rerun cannot multiply effects. A new interpretation of already accepted evidence is a proposed correction subject to validation, not replacement by default. Persist logical effects and their decision outcome consistently; if interrupted, recover without half-applied changes or premature alerts. Reevaluate concurrent changes against latest domain state. Failed notification dispatch cannot roll back valid recruitment facts. Recovery and resync honor manual corrections, deletion suppression and notification history. Exact concurrency, consistency and durability mechanisms belong to architecture.

## 15. Notifications and reminders (BL-14; FR-09)

A notification represents a committed significant development or due reminder, not raw email arrival. Separate in-app notice, device dispatch attempt, provider acceptance, actual delivery where observable and read/dismissed state. Never claim delivery solely from dispatch. Multiple devices may receive same logical notice; retry does not create another in-app notice. Access to deep links is authenticated and ownership-checked; deleted records resolve safely to unavailable. Default lock-screen text is generic and contains no compensation, recruiter contact or raw email details.

| Event | Proposed default |
|---|---|
| New application or routine acknowledgment | In-app recent activity; no default push. |
| Shortlist or meaningful advancement | In-app; push for shortlist or consequential advancement per preference. |
| Interview/assessment request, offer, rejection, hiring outcome | In-app plus push when enabled and current. |
| Material reschedule/cancellation | In-app plus push; supersede obsolete reminders. |
| Pending action with explicit approaching deadline | In-app and enabled reminder push. |
| Material review affecting urgent action or outcome | In-app plus enabled push; ordinary review stays in-app. |
| Historical import or replay | No old-event push; outstanding items visible, future valid reminders eligible. |
| Connection failure requiring user action | In-app and optional operational push; deduplicate repeated same failure. |

Proposed reminder offsets: interviews 24 hours and 1 hour before confirmed start; actions/assessments 24 hours and 2 hours before exact due time. User may configure or disable categories and offsets. Do not invent a time for date-only facts. If first discovered inside a reminder window, send at most one still-useful current alert rather than all missed reminders. Do not send an upcoming reminder after event time. Quiet hours default disabled until configured; when enabled defer nonurgent alerts, drop obsolete reminders, and allow urgent bypass only by explicit preference. Recheck stage, active schedule/deadline revision, action status, user preferences and authorization at dispatch. Notification deduplication is by logical event/reminder occurrence and recipient; reschedules generate distinct relevant revisions. Historical classification depends on effective time and import/recovery context, not merely processing time. Newly discovered current urgent actionable events after outage can receive one current notice with accurate timing; old outcomes are not presented as breaking news. In-app history remains available without push permissions.

## 16. User data, privacy and offline behavior (BL-15; FR-01,11,12)

Archiving removes an application from default active views, not history or outcome counts. Archived active processes remain eligible for relevant automation and reminders unless user pauses or deletes them. Deletion removes selected Kairo records and associated retained evidence/derived data according to policy; shared evidence supporting other records is retained only as necessary and must not expose deleted facts. Never delete Gmail. Present deletion scope and whether historical import may recreate data. Proposed default: retain minimal user-scoped suppression references for intentionally deleted sources/process identities where authorized, with no raw deleted message content; explicitly new candidacies must not be blocked by broad company/role suppression. Full erasure removes suppression references too; future fresh import may rediscover source data, and user must be informed. Account deletion stops access, processing, notifications and subscriptions and removes active personal data and caches when reachable; backups expire according to approved policy, and restore must not revive erased accounts. Exact retention durations and backup deletion mechanics remain open.

Export includes owned application/opportunity history, schedules, actions, decisions and available evidence references subject to retention and privacy; not OAuth secrets or unrelated mail. Disconnect stops new provider access and preserves retained records unless deletion requested. Offline snapshots are read-only, minimal and marked with last known sync time; no raw email or secrets by default. Offline state never claims current completeness, and offline mutations are not accepted. Sign-out/account switch clears user cache when executable; remote revocation cannot guarantee erasure on disconnected devices. All processing, including model context and evaluation datasets, respects ownership and privacy; unrelated content is discarded after necessary processing by default.

## 17. Dashboard and statistics (BL-16; FR-10)

Default home prioritizes outstanding/overdue actions, confirmed upcoming schedules, urgent reviews, recent meaningful changes and pipeline. Tentative schedules are distinguished. Missing information, stale data, pending interpretation and failures must be visible rather than represented as zero applications. Recent activity shows meaningful event/effective time with discovery indication where useful. Sort upcoming confirmed schedules by known start, then date-only/unknown items separately; actions by urgency and known deadline, with undated items still visible. User can inspect evidence and manual/automatic attribution.

| Metric | Definition |
|---|---|
| Total applications | Count distinct nondeleted confirmed candidacies, including archived and terminal; exclude opportunities and merged duplicates. |
| Active applications | Nondeleted applications whose current stage is active; archived items included in total with explicit visibility filter. |
| Stage count | One current stage per included application; sum equals included applications. |
| Opportunities | Distinct nondeleted nonconverted opportunities; active opportunity count excludes declined/closed. |
| Upcoming interviews | Distinct confirmed noncanceled future interview appointments, not number of applications. |
| Pending actions | Outstanding tasks, including overdue; exclude completed, dismissed, canceled. |
| Offers received | Applications with at least one valid offer-issued event in selected cohort, not number of amendments. |
| Current offer stage | Applications currently Offer Received, separate from historical offer count. |
| Outcomes | Counts of current terminal stages separately; reopened applications no longer count as terminal. |
| Rejection/hiring rate (if shown) | Current rejected/hired applications divided by all terminal applications in the selected cohort; show denominator and excluded active records; undefined for zero denominator. |

For time filters distinguish application cohort (known candidacy start in interval) from event activity (effective event time in interval). Unknown dates are displayed separately, never assigned import date as application date. Default lifetime metrics include archived records; visible pipeline may exclude archived with filter indicated. Recompute after corrections, merges, deletion and reopening. No predictive scoring or misleading conversion funnels in MVP.

## 18. Acceptance and regression scenarios (BL-17)

These cases supplement REQUIREMENTS.md AC-01–20. Expected results are domain outcomes, independent of implementation.

| ID | Input/scenario | Expected behavior |
|---|---|---|
| T01 | New acknowledgment, unique role and identifier | One application at Acknowledged, no invented Applied event. |
| T02 | Same employer, two roles, ambiguous rejection | Review; neither rejected automatically. |
| T03 | New thread with verified matching application identifier | Associate correct candidacy, retain provenance. |
| T04 | Same requisition, explicit new attempt after rejection | Separate candidacy, prior outcome unchanged. |
| T05 | Personalized outreach, then candidate interest | Opportunity progresses, application count unchanged. |
| T06 | Recruiter confirms selection interview for opportunity | Convert once to application at Interview. |
| T07 | Generic job digest | No opportunity/application. |
| T08 | Late older acknowledgment after interview | History recorded, stage unchanged. |
| T09 | Explicit new assessment after interview | Assessment if new primary phase established; otherwise parallel activity. |
| T10 | Interview rescheduled, old invitation replayed | New schedule active; old reminders suppressed. |
| T11 | Interview canceled without replacement | Schedule canceled, stage not automatically regressed. |
| T12 | Two proposed time slots | Tentative alternatives, no two confirmed appointments. |
| T13 | Ambiguous timezone | No fabricated instant; review if material. |
| T14 | Interview time passed | Elapsed/unknown attendance, no inferred completion. |
| T15 | Candidate sent requested confirmation | Complete response action if content and association support it. |
| T16 | Assessment deadline passes | Overdue, not rejected or completed. |
| T17 | Offer issued with partial compensation | Offer Received; missing terms unknown. |
| T18 | Offer accepted but joining unconfirmed | Record acceptance, not Hired. |
| T19 | Offer followed by explicit counteroffer and amended offer | Negotiation then Offer Received; preserve terms history. |
| T20 | Explicit rejection then generic recruiter newsletter | Terminal unchanged. |
| T21 | Explicit same-process reopening after rejection | Supported active stage if validated; old reminders not restored blindly. |
| T22 | Duplicate delivery, parallel processing and restart | Single logical event and notification; recoverable state. |
| T23 | Model output with fabricated role or invalid operation | No mutation; reject/defer as appropriate. |
| T24 | Prompt injection in message | No privileged action, external request or data disclosure. |
| T25 | User corrects association, then replay | Correction preserved. |
| T26 | Undo wrong match with later valid event | Preserve later event; review dependent changes. |
| T27 | User deletes application, history resync | Suppression honored; new distinct attempt still eligible. |
| T28 | Two users receive identical recruitment email | Independent records, no cross-user retrieval or deduplication. |
| T29 | Old historical interview import | Historical event, no stale push. |
| T30 | AI unavailable during sync | Pending recoverable processing; no guessed changes. |
| T31 | Attachment-only offer | Flag unsupported evidence; do not invent terms or offer from attachment existence. |
| T32 | Agency discusses two clients in one thread | Distinct processes or review; agency not assumed employer. |
| T33 | User pauses automation, then resumes | Deferred changes revalidated, no duplicates or stale alert flood. |
| T34 | Terminal transition with unrelated continuing obligation | Cancel obsolete obligations only; preserve explicitly continuing task. |
| T35 | Account deletion then backup recovery | Erased account not resurrected; Gmail unchanged. |
| T36 | Notification permission revoked | In-app notices retained; delivery not claimed. |
| T37 | Offline account switch | No prior user cache exposed; no false successful mutation. |
| T38 | Sent email quoting rejection for a different role | Attribution preserved; no wrong terminal transition. |
| T39 | Concurrent manual correction and AI proposal | Stale proposal revalidated; correction not overwritten. |
| T40 | Calendar revision conflicts without supersession | Review, no arbitrary replacement or misleading reminders. |

## 19. Evaluation and traceability (BL-18; NFR-13)

Maintain versioned synthetic or authorized/redacted examples with expected relevance, process identity, event types, extracted values/unknowns, stage outcome, action/schedule effects and expected abstention. Separate tuning and held-out evaluation; include ambiguous, adversarial, duplicate, chronological and multi-user cases. Measure discovery recall = true relevant discovered / all relevant; precision = true relevant discovered / all discovered relevant predictions. Measure automatic matching precision = correct automatically accepted associations / all automatically accepted associations (report new-record creation separately); report coverage = auto-resolved eligible decisions / eligible decisions. Report false merges, false splits, extraction correctness by field, abstention/review rate, unsafe mutation count, duplicate logical effect count and inference usage. Unknown or ambiguous gold labels should evaluate abstention rather than reward guessing. Report denominators, class breakdown and test conditions. Zero denominator is undefined, not 100%. Requirements targets remain proposed: discovery recall >=95%, precision >=90%, auto-match precision >=98%, zero unsafe mutations in curated regression suite. Deterministic invariants and isolation tests are mandatory; evaluation scores do not authorize unsafe exceptions. Model changes or rule changes require regression evaluation before rollout.

| Requirement | Business logic coverage |
|---|---|
| FR-01–03 | BL-01,02,03,11,13,15 |
| FR-04–05 | BL-03–07,12,13 |
| FR-06–07 | BL-06,08–10 |
| FR-08 | BL-03,04,11–13,18 |
| FR-09 | BL-07–09,13,14 |
| FR-10–12 | BL-01,05,15,16 |
| NFR-01–04,07,08,13 | BL-01–03,11–15,17,18 |

Performance, storage, accessibility, deployment, operational recovery and platform compliance remain requirements and architecture responsibilities; no domain rule waives them.

## 20. Proposed policy defaults and outstanding decisions

The owner accepted REQUIREMENTS.md as the baseline, but did not individually settle every D-01–11 choice. Use these as reviewable working assumptions rather than immutable product commitments.

| ID | Policy | Working default / unresolved item |
|---|---|---|
| P-01 | Mailbox/import (D-01,03) | One Gmail mailbox, 30-day configurable initial import, relevant sent/archived; automatic spam/trash exclusion. |
| P-02 | Opportunity conversion (D-02) | Distinct opportunity lifecycle; confirmed candidacy including selection interview qualifies. |
| P-03 | Stage semantics | Offer acceptance not Hired; non-linear phase transitions; no inactivity closure; explicit evidence for reopening. |
| P-04 | Attachments (D-04) | Email body and safe textual calendar data; flag material unsupported attachments. |
| P-05 | Retention/deletion (D-05) | Minimal evidence and optional suppression; exact retention, suppression lifetime, backup expiry and export policy require approval. |
| P-06 | Notifications (D-06) | Category defaults and reminder offsets in section 15; quiet hours opt-in. |
| P-07 | Reachability (D-07) | **Decided.** LAN-only access to Senyu for the initial release. |
| P-08 | Offline (D-08) | Read-only minimal snapshot; no offline writes. |
| P-09 | Automation (D-09) | Shadow evaluation, selective autonomy, stronger evidence for consequential changes; measured thresholds TBD. |
| P-10 | Targets (D-10) | Requirements targets provisional pending benchmark and representative data. |
| P-11 | Distribution (D-11) | Private deployment; public release compliance gate remains. |
| P-12 | Pause/archive | Sync may continue while automation paused; confirmed reminders continue; archive is visibility only. |
| P-13 | Hiring evidence | Explicit hiring confirmation/manual confirmation; candidate acceptance alone insufficient. |
| P-14 | Date-only deadlines | No fabricated instant; timezone-unknown exact overdue/reminders withheld unless user supplies convention. |

No implementation blocker prevents drafting architecture using these assumptions, but architecture must expose unresolved policies and avoid hard-coding unapproved retention, confidence thresholds or notification preferences. Product owner should review these before production enablement. Update REQUIREMENTS.md status/version and decision register when policies are ratified; do not silently change scope.

## 21. Architecture handoff

Architecture must realize the above ownership, evidence, matching, validation, consistency, recovery, correction, notification and privacy guarantees. It should compare retrieval and inference strategies against measured need and Senyu resource limits; support deterministic domain tests without an LLM; and explain how replay, concurrent changes and deletion preserve invariants. Choose data representation, APIs, synchronization, jobs, model interfaces, delivery mechanisms, security controls and deployment separately. Do not infer event sourcing, microservices, vector databases, queues or any particular framework as mandatory from this document. Keep AI interpretation separate from authoritative domain decisions regardless of stack. README.md follows architecture approval. Requirements and business logic changes should be traceable to corresponding tests and documentation revisions.
