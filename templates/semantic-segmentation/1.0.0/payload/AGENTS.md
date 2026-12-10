# Semantic segmentation task

Use the source data, annotation classes, patient mapping and split protocol selected for this task. Inspect annotation coverage and coordinates before preparing image tiles and masks. Partial or unknown coverage leaves unannotated pixels ignored. Overlapping classes need an explicit priority; a reviewed exhaustive region and its background class must be paired.

The dataset schema is `pathoreason.segmentation-dataset/1`: `classes` maps names to contiguous class IDs; `tiles` has `id`, `subject_id`, `slide_id`, `split`, `image_path` and either `mask_path` or `annotation_path`. Polygon tiles also declare level-0 `x`, `y`, output `width`, `height`, and `downsample`. Split by patient before sampling tiles. Keep test tiles in a separate manifest. Record physical scale and annotation provenance in the dataset documentation.

Run `runner.py preflight` for a synthetic forward/loss/backward check. Real fit/evaluation uses the existing controlled training service, with every config, manifest, image/WSI and label file registered as an input. Task-local source checks do not authorize execution. CUDA performance and memory need their own bounded resource check; the MIL bag-specific pilot is not evidence for an image segmentation loader.

The initial implementation is a small U-Net baseline with cross entropy over supervised pixels. It provides train/validation fitting, a separate test evaluation phase, and per-class Dice/IoU with patient-balanced aggregation. It does not yet implement whole-slide sliding-window stitching, augmentations, instance segmentation or cell detection. Report these capabilities accurately. Improve the task within the study's chosen scientific scope and keep versions and failed runs.

Use `runner.py train --config <registered-config> --phase fit` for a fit unit; declare `checkpoint.pt`, `history.json`, `metrics.json` as outputs. For a dependent evaluate unit, set `checkpoint_unit_id` in its separate config and `depends_on` in the controlled plan. The runner resolves `checkpoint.pt` from the supervisor's dependency receipt. A previously registered checkpoint can instead be an explicit `checkpoint` input. Evaluation emits `metrics.json`; fit and evaluate manifests remain separate.

Prepare overlay previews of image, reference and prediction before drawing conclusions. Shape agreement alone does not verify coordinate alignment. Distinguish route resolution, data checks, model execution, full-slide inference and scientific validation.
