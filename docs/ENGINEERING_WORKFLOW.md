# Thangix Engineering Workflow

This document defines the default development and verification process for Thangix. Its goal is to preserve correctness and security while minimizing repeated work on personal Android devices.

## 1. Repository inspection

Before changing code:

- Inspect the current target branch, recent commits, related files, open pull requests, and relevant CI results.
- Read the existing language/runtime contracts and tests before changing behavior.
- Check whether the requested work duplicates or conflicts with an existing branch or pull request.
- Treat the repository state, not an old local ZIP or conversation summary, as authoritative.

## 2. Change planning

For each change:

- State the problem, intended behavior, affected components, and compatibility risks.
- Prefer the smallest focused change.
- Preserve language semantics unless an explicit language-design decision authorizes a change.
- Keep custom `.thx` imports disabled. Import sources and paths must remain restricted to the trusted built-in allowlist.
- Do not add dependencies without a clear need and explicit review.

## 3. Verification levels

### Level 1 — Every change

- Review the complete diff for scope, correctness, and accidental edits.
- Run focused tests for the changed behavior where an execution environment is available.
- Add regression tests for bug fixes and changed contracts.
- Update relevant documentation and changelog entries.

### Level 2 — CI for code or test changes

Use GitHub Actions as the default full verification environment. The existing test workflow runs the unit suite and example programs on Python 3.10/Linux, Python 3.12/Linux, and Python 3.12/Windows.

Do not ask for a local Android test merely to repeat a CI check that does not depend on Android-specific behavior. A passing CI run must be checked on the exact commit under review; do not infer success from an earlier commit.

Documentation-only changes should not trigger expensive code verification unless the documentation change modifies executable examples, workflow configuration, or a technical contract that requires tests.

### Level 3 — Device-specific verification

Use Termux/Android only when the change depends on Android, AArch64, the installed Python build, filesystem behavior, terminal behavior, or another device-specific property that CI cannot represent.

When device verification is necessary:

- Give the user one consolidated command sequence.
- Avoid repeated downloads and extraction; prefer updating an existing Git checkout when available.
- Do not ask for repeated benchmark runs without a stated measurement reason.
- Never require a full benchmark for an ordinary correctness or documentation change.

## 4. Performance work

Performance optimization requires evidence, but benchmarking is not a routine step for every change.

- First inspect the relevant code path and existing benchmark/profile evidence.
- Use CI smoke benchmarks for execution-health checks only; do not use noisy shared-runner timings as release performance thresholds.
- Run a full benchmark only when evaluating a performance-sensitive change or investigating a measured regression.
- For a valid A/B comparison, use the same device, Python version/build, power/thermal conditions, workload, warmup, repeat count, and scale.
- Compare the same metric and workload. Report sample count and variability; do not present normalized interpreter-step timing as isolated operation cost.
- If the measurements are noisy or the configurations differ, label the result inconclusive rather than claiming a speedup.
- Keep benchmark artifacts/results with the relevant commit or pull request when practical.

## 5. Pull requests and release safety

- Use focused branches and pull requests for code changes.
- Review the diff and exact-commit CI before considering a change complete.
- Keep uncertain or insufficiently validated work in Draft.
- Do not merge, publish, or release without explicit user authorization.
- Never weaken import restrictions, resource limits, rollback behavior, or other security controls to improve benchmark results.

## 6. Completion report

Every completed change should report:

- Branch, commit, and pull request (if created).
- Files and behavior changed.
- Tests and CI runs actually verified, including commit and environments.
- Security/compatibility considerations.
- Remaining uncertainty and whether Android verification is genuinely required.

A change is not described as verified unless the corresponding checks have actually passed.
