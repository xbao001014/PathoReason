# Training telemetry and numerical qualification (2026-11-27)

Development-only follow-up to the innovation evidence workflow in `INNOVATION_IDEATION_EVIDENCE.md`.

## Observed failure and public repair

Training accepted legal unit identifiers containing decimal points, but `training_progress.output_dir` applied a narrower regex and could not open their logs. It now validates run/unit path components with the public `Identifier` contract, while retaining exact receipt-path matching, descriptor-relative opens, no symlink traversal, bounded reads and project/attempt isolation. Completed `metrics.json` files may expose an `epochs` array as well as `rows`/`history`.

The current abnormal matrix was stopped through the public training API after the user chose to stop and review. Its goal was paused during maintenance. Completed/stopped attempts, original code snapshots, approvals, results and cumulative charges remain. Revising a goal's objective clears its old wait reference; changing only its turn limit retains that wait. This never stops a job, changes a training approval or resets usage. Historical waits remain in goal events.

## Numerical evidence and limits

In the affected case, one completed BF16 unit showed loss spikes and near-chance AUC; a different parameter value in FP32 had less extreme early losses. Parameter value and precision changed together, so these trajectories cannot establish a precision effect. A bounded synthetic CUDA forward/backward probe of the frozen operator found that the actual autocast path already performs LSE reduction in FP32. A proposed explicit cast made no difference there. No speculative operator patch or patient-data retraining was applied.

A short throughput pilot's initialization loss/gradient tolerance does not establish multi-epoch stability. The current public automatic pilot therefore compares three **FP32** profiles (serial, CPU prefetch, CPU+GPU prefetch). It rejects freezing reduced precision through that short-pilot route. Existing reduced-precision records remain readable; affected formal plans report `precision_review_required` and cannot relaunch through this gate. Independent stability qualification is future work, not an implemented override. This is a conservative execution restriction, not a diagnosis or guarantee that FP32 fixes learning.

Scientific parameters, effective batch, sampling and existing budget rules stay fixed. Old tasks/snapshots are never hot-patched. Recommended immutable MIL template `1.0.7` documents this policy; old templates remain intact.

## Verification and activation

Regression tests exercise decimal/colon/160-character identifiers, unsafe components, symlinks/FIFOs, completed epoch arrays, unchanged ledgers, unqualified-precision rejection without parent mutation, template digests and goal revision/resume with a stale wait. Logs and bounded synthetic probe receipts live under `/data/bxn/PathoReason-dev/acceptance/progress-numerics-20261127/`.

Reload the development app and refresh native Skill instances only while no model turn or training is active. Resume the same goal with a revised, review-only objective, preserving project/goal/training budget counters. The research Agent must produce new versioned evidence and planning materials itself. It must distinguish execution anomalies from scientific negative results and stop before any new pilot or formal training. Delivery is not updated.

Engineering tests establish covered behavior, not improved research quality, numerical convergence or clinical validity. Actual revised ideation calls and deliverables must be assessed separately; see the frozen-input/model/budget evaluation protocol in the innovation documentation.

### Development verification receipt

- Final targeted suite: **111 passed** (`test_training_progress`, `test_gpu_pilot`, `test_task_workspaces`, `test_continuous_training_repair`, `test_goals`, `test_innovation_evidence`); frontend production build passed. One existing Starlette deprecation warning and Vite chunk-size warning remain.
- Real HTTP reads after reload returned epoch 8 and epoch 2, nonempty logs and no notices for both decimal-name units. Exact plans, approval, budget, attempts and charged usage matched the stopped snapshot.
- Native refresh: `runtime/control/native-refresh-1795769175938208036.jsonl`; the native engine process was retained. The same goal resumed through public revise/resume with unchanged budget settings; only subsequent model work incurs normal existing usage.
- Developer-authored handoff: project `outputs/engineering-training-diagnostic-20261127-v1.md`, artifact `art_30ed296f74daeef6cec98964c8f08158`, explicitly separated from autonomous Agent evidence. Actual resumed ideation behavior is recorded independently in the acceptance directory.
