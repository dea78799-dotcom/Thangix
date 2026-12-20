# Type System v1 — Acceptance Matrix

**Last CI-validated implementation/test head:** `e732a5c52a3e5bafd22bd03d2bbfa347dcebaad2`  
**Status:** Implementation candidate; not accepted for release.  
**Scope:** Static analysis only. Runtime compatibility and Android/Termux validation remain release gates.

This matrix separates implemented behavior from release acceptance. A passing unit suite does not by itself prove every language rule or platform behavior.

| Area | Acceptance criterion | Evidence in repository | Status |
|---|---|---|---|
| Type model | Primitive, composite, nominal, Function, Union, Any and Unknown representations are valid and immutable | `tests/test_types.py` | Covered |
| Type-shape safety | Reject malformed composite shapes; cap type depth at 128; cap Union members at 64; preserve opaque extension kinds | `tests/test_types.py` | Covered |
| Expression inference | Literals, arrays, dictionaries, operators and indexing infer conservative types | `tests/test_type_checker.py` | Covered |
| Operator diagnostics | Known incompatible operands produce stable diagnostics; Any/Unknown remain permissive | `tests/test_type_checker.py` | Covered |
| Assignment and mutation | Reassignment and indexed writes widen or invalidate types without unsound narrowing | `tests/test_type_checker.py` | Covered |
| Alias identity | Direct aliases, rebinding, sibling widening, captured returns, parameter forwarding, function rebinding, captured-source rebinding, stale-summary cleanup on binding replacement, function-factory call rebinding, function rebinding from struct fields/method calls, nested collection returns through parameters/helpers, captured bindings, local alias forwarding, and ambiguous nested returns preserve or invalidate provenance conservatively | `tests/test_type_checker.py` | 517-test suite passed on the stacked feature branch head in Run #229 |
| Function inference | Arity, parameter constraints, return unions, fallthrough Null, unreachable returns and recursive base cases | `tests/test_type_checker.py` | Covered; CI passed |
| Mutation effects | Mutating user functions, forwarding helpers, indexed writes, struct methods and struct-valued arguments invalidate caller-visible state conservatively | `tests/test_type_checker.py` | Covered; CI passed |
| Dynamic dispatch | Unknown/Any callees invalidate mutable collection arguments and tracked aliases | `tests/test_type_checker.py` | Covered; CI passed |
| Struct fields | Field inference and mutation through instances, parameters, methods and array-selected instances | `tests/test_struct_field_inference.py`, `tests/test_type_checker.py` | Covered; CI passed |
| Built-in contracts | Runtime registry and static signatures agree on names, arity and sampled return categories | `tests/test_stdlib_signature_contract.py` | Covered; CI passed |
| Standard-library contracts | Module/member inventory, arity, constants and sampled return categories match runtime | `tests/test_stdlib_signature_contract.py` | Covered; CI passed |
| Diagnostics | Stable type errors include source locations; recursion exhaustion becomes E5198 | `tests/test_type_checker.py` | Covered; CI passed |
| Semantic Core ordering | CLI check pipeline runs Semantic Core before TypeChecker and preserves semantic diagnostics; unsupported AST statements and expressions fail closed | `tests/test_cli.py`, `tests/test_semantic.py` (`E5099`), `tests/test_type_checker.py` (`E5199`) | Regression tests passed in Run #229 |
| Diagnostics documentation | README, Language Specification, and Type System Design describe the actual static-check pipeline and stable diagnostic codes | `README.md`, `docs/LANGUAGE_SPECIFICATION.md`, `docs/TYPE_SYSTEM_DESIGN.md` | Source reviewed; documentation review is not a CI test |
| Non-execution guarantee | Type analysis never enters the interpreter execution path | `tests/test_cli.py`: `test_check_command_validates_without_executing`, `test_check_command_never_enters_runtime_execution_path`; `tests/test_semantic.py`: `test_semantic_analysis_does_not_execute_program` | Regression tests passed in Run #223; broader callback instrumentation remains pending |
| Runtime compatibility | Static checking remains non-executing; the only intentional runtime-contract delta is the documented 10,000-argument cap on built-in `print` and `io.print` | Runtime boundary regressions plus all 11 examples in Run #229; broader before/after behavior review remains required | Partially validated; final compatibility review pending |
| Platform validation | Full suite and examples execute on Android/Termux using the supported device/runtime configuration | No physical-device run recorded for this candidate | Pending |
| Release integration | Stacked changes are reviewed together and accepted on the intended base branch | PR #37, PR #40 and PR #65 remain Draft | Pending; do not merge |

## Required release gates

1. Semantic Core → TypeChecker ordering and fail-closed handling for unsupported AST nodes have regression coverage and passed Run #229.
2. Strengthen instrumentation tests proving type analysis does not execute built-ins or external side effects; current CLI tests guard both the runtime entry point and interpreter execution path. Broader callback instrumentation remains pending.
3. The latest mutable-alias provenance regressions, including nested parameter/captured returns and stale function-summary rebinding, passed Run #223. Continue final review for any unmodeled alias path before release.
4. GitHub Actions Run #229 validated the stacked feature branch at exact commit `e732a5c52a3e5bafd22bd03d2bbfa347dcebaad2` across Python 3.10/Ubuntu, Python 3.12/Ubuntu, and Python 3.12/Windows. Each environment ran 517 unit tests and all 11 `.thx` examples successfully. Re-run if implementation or test code changes.
5. Run the full unit suite and all `.thx` examples on Android/Termux; record device, Python version, commands, and results.
6. Review compatibility and diagnostics documentation against the implementation. The language and standard-library references now document the 10,000-argument limits for `print` and `io.print`; the Type System Design documents this intentional runtime-contract delta and the static-check pipeline. Broader before/after runtime compatibility review remains required.
7. Obtain explicit approval before merging. All stacked PRs must remain Draft until the user authorizes the merge.

## Current CI evidence

GitHub Actions Run #229 (ID `50604490573`) completed successfully on the stacked feature branch at exact commit `e732a5c52a3e5bafd22bd03d2bbfa347dcebaad2`. All three matrix jobs passed:
- Python 3.10 / Ubuntu: 517 unit tests and all 11 `.thx` examples.
- Python 3.12 / Ubuntu: 517 unit tests and all 11 `.thx` examples.
- Python 3.12 / Windows: 517 unit tests and all 11 `.thx` examples.

This is GitHub Actions evidence for the stacked feature branch, not physical Android/Termux validation or final release acceptance.
