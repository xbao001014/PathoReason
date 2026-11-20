# Original-raster method illustration route

In the ordered manuscript workflow, generate the method figure during M4,
store its original, receipt, specification, caption and visual review under
`03_manuscript/figures/<figure-id>/`, and link it from the Methods draft.
The draft author gate binds these files; M5 checks them. Stage 11 copies and
packages approved originals, never silently generates a missing method figure.
The all-at-once legacy formatter may still use the original generation route.

The method figure depicts verified architecture and information flow, not measured
results or primary research imagery. SVG reconstruction is optional and independent
of image generation. Preserve the generated PNG/JPEG bytes without upscaling or
claiming editability.

Before writing the visual brief, apply the **Choose the figure's explanatory role**
section in [methodology-figures.md](methodology-figures.md). A requested model
principle figure must visualize its mechanisms, not only list modules or training
steps. Review that explanatory quality as well as exact labels and connections.

The orchestrator supplies `method_figure_generation` settings:

- `auto`: use the existing image tool for the manuscript **Codex harness**; other
  harnesses use the configured API model, or retain a manual task if unset.
- `codex`: available only with the Codex harness; never silently switch providers.
  Check real tool availability. The original image2/imagegen route is retained,
  but a Codex CLI installation does not necessarily expose that tool.
- `api`: use the registered adapter; initially Seedream on mainland Ark.
- `manual`: consume reviewed existing assets and prepare a manual handoff.

Freeze methodology, module specification, exact labels and connectors, caption,
alt text and a deidentified conceptual visual brief. The provider receives the brief and the explicitly attached reference images.
The adapter hashes methodology source files locally. Do not transmit an unpublished manuscript or
patient material outside the user's authorized scope.

For API generation write request JSON with `config` (provider, model, api_key_env,
size), `prompt` and `sources` (file paths). Run:

### Composition reference (canonical method graphs only)

Prompt-only generation rewires the same graph even with correct labels: arrows
land on the wrong node, numerator/denominator swap, and the residual -> AB-MIL ->
regression-head edge is mis-drawn. When the request binds a canonical method graph
(the enrolled semantic contract), `scripts/study_io.py image` renders a
deterministic **PNG composition reference** from that graph and sends it to
Seedream as the *only* reference image:

- The reference is host-owned. Do not pass `reference_images` yourself on this
  path; a caller-supplied list is rejected (`raster_reference_images_host_managed`)
  before any paid call. Only generic, non-enrolled figures keep the manual
  `reference_images` route.
- The reference PNG is written under `<output>/reference/composition-reference.png`
  with `reference/receipt.json` (graph SHA-256, PNG SHA-256, dimensions, exact
  prompt). It is a layout aid, never the final figure and never an SVG.
- The request `prompt` stays the host-rendered brief (style preamble, variant
  title, every node label and directed edge) plus one fixed line requiring the
  attached reference's nodes, endpoints, labels and arrow directions to be kept
  verbatim; style may only decorate. Do not hand-edit this prompt.
- The Seedream **original PNG/JPEG** remains the only body candidate and still
  requires the real independent visual review; the reference never substitutes
  for it. A failed generation leaves the reference on disk only for inspection and
  must not be repackaged as the figure.

Inspect the reference before assuming it is usable; if a node label, connector or
arrow is wrong there, fix the canonical graph/evidence and regenerate — do not
patch the PNG.

### First-pass modality references (generic method figures)

Compose the initial figure from the verified inputs, operations and outputs.
Use color, symbols and imagery when they convey a distinction or explain a
step. For generic single pathology methods figures, follow pathology-manuscript-figure-planning/references/method-composition.md: attach the study-specific composition board and any selected modality references in the documented order.

For a modality transition, identify the input, operation and target in the verified
blueprint. Attach matching licensed public images in the first request using
`reference_images` (project-relative PNG/JPEG paths, up to four total). Order
selected modality references by data flow. When the first image is tissue,
bind it with `tissue_condition_sha256`.
Map each index to a node and role in the brief. Keep private case images local.
Use a small recognizable window at the appropriate node. Reserve the main area
for the method, its branches and outputs. For a visual translation study, a
separate detail panel may show the modalities at a comparable scale.

Save each reference's source, license, credit and hash with the design. Compare
the request order and candidate reference hashes to the design. Inspect the
original raster at manuscript size for legible mechanisms, correct edges and
visual balance. A target appearance reference illustrates the modality; a claim
of registration or measured model output requires corresponding project evidence.

For a targeted correction after inspecting an existing candidate, optionally add
`reference_images` (up to four local PNG/JPEG paths). The adapter sends those
images, records their source hashes and writes a new candidate; it never
overwrites the source. Use an edit only within the authorized image scope.

```sh
python3 scripts/generate_method_figure.py --request request.json --output-dir 03_manuscript/figures/method/new-candidate
```

The script requires a new directory, issues one request, and saves original bytes
and `candidate.json`. Credentials are read from the execution host's environment;
never place their values in files or prompts. It does not retry after network
failure; verify provider billing/task status before considering a new attempt.

Generated images are `pending_review`, never automatically author approved.
Review exact labels, topology, module semantics, caption agreement and readability
at final print size. Keep unresolved issues explicit. A candidate can appear in a
clearly labeled review preview, with pending acceptance at the existing draft author
gate. Do not invoke `--author-approved-raster` on the agent's own authority.
After actual author acceptance, use the existing raster packaging script and
preserve the candidate receipt alongside the final asset manifest. That script's
hash/format/size checks remain required. No new automatic scientific approval is
introduced by routing or a successful HTTP response.

If the tool, model or credential is unavailable, preserve the manual-art task.
Do not pretend the image exists or use a different provider without configuration.
