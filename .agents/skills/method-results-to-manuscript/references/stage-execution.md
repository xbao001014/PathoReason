# Stage execution and evidence

The host's current author gate remains authoritative. These are work dependencies,
not new author approvals. Execute inline using the configured research Agent.

For hosted work read the checkout's
`skills/baseline-comparison-writing/references/research-to-paper-scope.md`.
The dependency table is conditional on the work actually performed. A narrow
prose/label correction does not restart literature discovery, all statistical
checks or conceptual image generation. Reuse exact-version verified unchanged
materials and record that reuse; recheck changed claims, sources and displays.
An applicable dependency must be completed, but an unrelated checklist item is
not a blocker. Internal author-requested assessment uses the host's evidence and
author gates, not an invented editorial invitation or target-journal intake.

## Required dependencies by work

| Work | Explicitly load | Read and execute | Observable output |
| --- | --- | --- | --- |
| Literature discovery or background strengthening | paper-lookup; citation-management; academic-research-suite | paper-lookup references for each queried database; ARS literature_strategist_agent.md | dated queries/endpoints, retrieved identifiers and access levels, deduplicated bibliography, claim-to-source locators |
| Baseline/comparator planning, drafting or substantive scientific revision | baseline-comparison-writing | its references/paper-patterns.md; authoritative comparison results and latest synthesis/adjudication | comparator inventory in argument/literature, manuscript comparison table or equivalent, SHA-bound baseline_comparison_review.json registered as baseline_review |
| Synthesis and prose drafting/revision | scientific-writing; academic-research-suite; anti-defensive-writing | this skill's authorial-voice.md; scientific-writing references/evidence_workflow.md; ARS draft_writer_agent.md | paragraph evidence plan and public scientific argument, revised manuscript, SHA-bound reader_facing_style_review.json and reader_facing_voice_report.json |
| Pathology figure selection in blueprint, before draft rendering, or during substantive figure revision | pathology-manuscript-figure-planning | its references/selection-rules.md, method-composition.md for the generic single-figure composition board, applicable panel-recipes.md and clinical-figure-design.md for DCA/calibration, seed comparisons or H&E inputs; current claims, protocol and evidence | existing figure_plan with main/supplementary panel roles, evidence and gaps; actual manifest/audit for rendered figures. For draft and scientific revisions, follow the planning Skill’s references/figure-validation.md and run the manuscript figure preflight on the exact manuscript and figure manifest. If an execution evidence contract is enrolled, also read references/semantic-validation.md and use the host evidence command for the main variant, actual data path and condition-keyed result blocks |
| Pathology conceptual illustration in draft | pathology-figures; pathology-mil-paper-figures; scientific-schematics; manuscript-to-latex (figure capability only) | manuscript-to-latex references/methodology-figures.md and references/raster-generation.md; relevant task reference selected by pathology-mil-paper-figures | evidence-bound visual brief, actual Seedream original, provider receipt, caption, image inspection and manuscript binding |
| Numerical plots changed | scientific-visualization | its relevant plotting/export reference | data-bound plots and source/units/uncertainty verification |
| Statistical interpretation reviewed | statistical-analysis | relevant reported-statistics reference | reported analysis/uncertainty review; no new experiment authority |
| Actual tissue/patch/attention panels | histolab via pathology-figures | coordinate/scale references | real image source and mapping; generated art is never specimen evidence |
| Model-assisted peer review after draft approval | peer-review; anti-defensive-writing (record review); baseline-comparison-writing for comparison claims | applicable intake/evidence references; verify draft semantic/voice and comparison records | located review findings, including missing/stale records, subject to author adjudication |
| Frozen-content typesetting/delivery | manuscript-to-latex; anti-defensive-writing (verification only); documents/pdf if actually available and needed | verify approved-manuscript style/voice reports before packaging and page-QA references | source/PDF/page checks and exact-byte style verification; missing reports are explicit, never silently repaired by rewriting frozen content |

Attempt each applicable native `skill` load. A current native failure may use a
permitted direct read of its actual SKILL.md, recorded as a fallback, not native
success. Read relevant companion files completely; discovery listings are not
file reads. Reuse still-present instructions within a turn; after context loss,
read them again. Do not treat an old failure as present unavailability.
If a read is capped or paginated, continue from its reported offset through the
end of the required text. A file hash, line count or successful fetch does not
prove that omitted text was read. Record partial reads as partial; for long
research sources, identify the sections actually examined and their locators.

Complete the applicable loads and companion reads BEFORE the dependent search,
draft or paid image request. Loading a skill after producing its output does not
retroactively demonstrate execution: apply its checks and revise as needed.
Do not skip required dependencies merely to finish a packet quickly. If a
required dependency remains incomplete, identify it as an unresolved blocking
issue in the CURRENT draft review and set audit_status=blocked. Another skill
covering a similar topic is not an unrecorded substitute.

Publish a versioned `skill_usage` report with work item, skill, load route,
actual tool-call identifier when available, companion paths and hashes, and
output paths/artifact IDs. Missing call IDs are unknown, never invented.
Distinguish discovered, loaded/read, executed and verified. This self-report
is audit evidence, not host attestation; compare it with the native trace.
Mark conditional skips with reasons. For a narrow correction, verified prior
literature can be reused with its source/version binding; background expansion
requires fresh targeted discovery and synthesis.
Budget exhaustion is an incomplete required dependency, not a conditional skip
or successful execution. Before checkpointing, include every review material's
artifact ID in checkpoint evidence, including reused artifacts. Rebind manifests
and audits to the new manuscript/image bytes; partial outputs do not constitute
a complete replacement packet.

## Source-to-display review

For quantitative drafting, substantive revision and manuscript/figure review on
PathoReason, read `skills/baseline-comparison-writing/references/source-to-display-review.md`
from the host checkout. Reconcile actual source fields with the revised prose,
tables and rendered figures, including denominators, aggregation order, contrast
and interval direction and numerical axes. Document locators and observed checks
in existing comparison/figure/integrity records; a new SHA or preflight pass is
not a fresh semantic review. Preserve existing author gates and frozen sources.

## Introduction and research rationale

For result synthesis, manuscript planning, substantive drafting and review on
PathoReason, read `skills/baseline-comparison-writing/references/outcome-reporting.md`.
Apply its interpretation, placement and readable-name guidance in the existing
argument, figure plan and comparison review. A technical failure is not a negative
scientific result; null or contrary results are not automatically supplementary.
Review the actual disposition and version, not just whether the file was loaded.

For predictive/model-comparison manuscripts explicitly execute
`baseline-comparison-writing`, including negative-result studies. Integrate its
comparison inventory with the literature and argument materials below, rather
than creating an unrelated bibliography. At draft/scientific review include its
exact-version `baseline_review` and reference its findings in integrity. Existing
approved delivery and presentation-only changes do not acquire a retrospective
scientific gate merely because this dependency was added.

Read the current introduction and identify missing evidence roles before searching:
disease/task significance, existing clinical/pathology assessment and its limits,
computational pathology and representation/MIL approaches, closest work and
conflicting findings, the specific unresolved question, and why the present
comparison/intervention can answer it. Adapt paragraph count to the topic.

For each substantive paragraph record its purpose, supported claims, source
identifiers, evidence level and exact locators where available. Write a public,
evidence-backed rationale: established knowledge → specific limitation or
uncertainty → research question → justified design choices → bounded contribution.
Explain why each major comparison exists. This is a scientific argument, not
private model reasoning or an invented history of how the authors conceived it.
Do not invent preregistration, prior hypotheses or a novel mechanism retrospectively.

Use foundational and relevant recent primary sources for distinct claims. A
minimum reference count cannot certify depth: avoid citation padding and broad
claims supported only by abstracts. Seek full text for central claims; if it is
unavailable, narrow/remove the claim or state the evidence gap. Preserve negative
results, the actual prediction target and all test-use limitations. Publish
`literature` (search/evidence matrix) and `argument` (paragraph/rationale coverage)
with the draft packet; integrity review checks their agreement with the manuscript.
When a source's verification level changes, reconcile that source's status in
the manuscript reference entry and introductory note, BibTeX notes, citation
report and evidence matrix. An unchanged reference set does not make an old
bibliography current. Distinguish abstract verification, full-text access and
the sections actually read consistently across all submitted materials.
Evidence gaps affecting claims already asserted in the current draft belong to
the current integrity review, not a generic "before submission" checklist. Resolve
them by checking the source or narrowing/removing the unsupported assertion;
otherwise mark the affected claim as a blocking issue. Map paragraph locators to
the actual manuscript, not an aspirational outline. Replacing "preregistered"
with "prespecified" still requires dated plans preceding the relevant analyses;
without that evidence use an accurate descriptive account, not a global synonym.

## Seedream during draft

On PathoReason, an authorized conceptual pathology/study illustration uses
`scripts/study_io.py image` with the configured Seedream adapter. Read the figure
references before writing the brief. Use a deidentified conceptual prompt and
local evidence paths in `sources`; only the prompt is sent, sources are hashed
locally. Depict pathology-to-patch-to-representation-to-aggregation/endpoint
relationships and scientifically relevant internal interactions. A grid of
experiment boxes does not satisfy a requested pathology illustration.

Generated tissue motifs must be clearly labeled schematic/AI-generated, never
presented as patient histology or measurements. Numeric results remain ordinary
data-derived plots. User-requested Seedream output cannot be replaced with a
matplotlib/SVG block diagram, another provider, or a textual promise.

Issue one candidate request within the authorized scope, preserve candidate.json
and original bytes in a new version directory, and inspect the image/caption.

For a method figure the independent visual review is host-orchestrated: run
`scripts/manuscript_visual_review.py --project PROJECT --figure <rel> --blueprint <rel>
--candidate <rel> --output <audit dir> --source-conversation CONV --source-turn TURN`.
Do not author a `visual_review` JSON yourself nor mark it `passed`; the host performs
the isolated blind-read and comparison, signs the receipt, and the draft gate
(`check_figures`) re-validates it. A `blocked` review is a declared blocker, not a
pending "inspect yourself" note until the host entry is actually run.
For targeted edits, record requested changes separately from observed results.
A successful provider response does not establish that a requested classifier,
label or connection was actually corrected. Without visual evidence, summaries
must say "requested; verification pending", not "fixed". Existing blocking issues
require a corrected and freshly audited packet before author approval; visual
review or an author comment alone cannot waive a recorded integrity blocker.
