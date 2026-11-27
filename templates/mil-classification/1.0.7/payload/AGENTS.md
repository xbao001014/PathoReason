# MIL classification task

This repository is task-local and can be adapted by the research Agent. Preserve the imported Git history. Commit all execution files, then register a new revision with expected_revision before checking/freezing. Do not put patient manifests, credentials, features, checkpoints or results in Git. Keep them in controlled input/output storage with references and digests.

The template uses the explicit public MIL builder, copied with its upstream dependencies and license. Supported adapters are MEAN_MIL, MAX_MIL, AB_MIL; other requested models remain explicit adaptation gaps, never silently remove them from a benchmark. Use numeric dropout and an explicit task configuration. The example is a schema example, not a scientific protocol or execution authorization.

A source-structure check does not prove trainability. The task-local runner uses the same builder for CPU preflight and training. Real execution needs immutable environment and input bindings, external isolation, matrix/compute authorization and a hard budget. The current platform source snapshot alone does not supply these.

Outputs, failed attempts, evaluation versions, test exposure and costs are append-only research evidence. A changed scientific objective generally creates a child task; implementation repair retains this task and creates a new commit/revision. Public updates are reviewed and applied by the Agent to a new revision, never hot-patched into a run.

The default single-patient loaders map uncompressed ZIP-format PyTorch feature storage and use a view for contiguous single-bag batches. HDF5 and legacy PyTorch serialization retain their existing readers. Task adaptations that write to input features in place should copy the tensor before modifying it.


An authorized CUDA fit may run a short performance preflight before the first epoch. Keep the call to profile_train_loader after constructing the training loader. A custom adapter can pass its own epoch function or call mil_performance.profile_loader with a callback that builds fresh optimizer and model state. Opt in only for a thread-safe dataset with no global RNG during item reads. Never pass validation or sealed inputs to the benchmark.


## Continuous experiment lifecycle

This template uses the platform training-execution Skill and public executor for the full experiment lifecycle. Load that Skill before preparing or repairing an experiment; the task repository does not itself grant execution authority.

1. Declare the scientific protocol, complete matrix, exact input identities and split_input_id, then check/freeze source and prepare the experiment. The user confirms the initial concrete scope and independent training budget once.
2. In continuous mode, wait on the registered background run and inspect its real receipt. Browser/model replies are not training completion; never poll a long job with the model.
3. After a technical failure, inspect the raw error, fix task code, commit/register/check/freeze a new source revision, and call repair on the SAME approved experiment with expected_revision, snapshot_id, reason and a new idempotency_key. Do not supply plan or plan_path. Put implementation notes in reason, never in protocol.
4. The server preserves approved scientific declarations and automatically queues eligible repairs for an active continuous goal. Checkpoint waiting with the returned run_id. Do not request another budget confirmation or launch the same repair twice.
5. Preserve completed units, failures, cumulative wall/GPU usage and the original attempt window. Continue only within remaining budgets and per-unit attempts. Data, split, matrix, parameter or resource changes require actual scope review. Stop/cancel/pause, exhausted allowance, unresolved execution and sealed-test recovery keep their gates.

An ordinary non-continuous conversation does not enable automatic retries. Explicit initial approval remains required for every new experiment. Source/input checks are engineering checks and do not grant scientific approval.


## GPU resource pre-experiment

Before requesting formal CUDA approval, call training `pilot_prepare` with the formal experiment ID and revision. It creates a separate draft with its own bounded budget; ask the user to approve only that GPU pre-experiment. Samples come exclusively from the registered training split and include the largest bag. Learning rate, effective batch size, sampling and model scientific parameters are fixed. Compare ordered CPU/GPU prefetch in FP32 only; never change patch sampling, a model, or use validation/test features for speed selection.

After every pilot unit completes, inspect `gpu-pilot.json`, then call `pilot_freeze` on the parent formal experiment using its latest revision. Reports must verify numerical tolerance, real optimizer updates, VRAM headroom and repeated throughput. Incomplete, timed-out or failed baseline trials cannot unlock formal training. Retain a verified baseline when alternatives fail or have no stable speed gain, and explain that result. Request formal approval after freezing. Pilot approval never authorizes formal epochs. Measurements are engineering evidence, not scientific validation or guaranteed full-dataset speedup.

Reduced precision is not qualified by a few throughput steps or initialization-only loss/gradient agreement. Do not select BF16 for formal training through this pilot. Preserve old measurements and failed trajectories as evidence; prepare an FP32 profile through the normal pilot/approval flow. A completed executor unit can still have collapsed predictions and is not scientific success.
