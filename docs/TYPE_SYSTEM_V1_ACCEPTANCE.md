# Type System v1 — Acceptance Matrix

**Candidate revision:** `35a2416f5b5570c3cbd884d25bf76521c6112d20`  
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
| Alias identity | Direct aliases, rebinding, sibling widening, captured returns, parameter forwarding, function rebinding, captured-source rebinding, stale-summary cleanup on binding replacement, function-factory call rebinding, function rebinding from struct fields/method calls, nested collection returns through parameters/helpers, captured bindings, local alias forwarding, and ambiguous nested returns preserve or invalidate provenance conservatively | `tests/test_type_checker.py` | Expanded regression added; exact-head CI pending |
| Function inference | Arity, parameter constraints, return unions, fallthrough Null, unreachable returns and recursive base cases | `tests/test_type_checker.py` | Covered |
| Mutation effects | Mutating user functions, forwarding helpers, indexed writes, struct methods and struct-valued arguments invalidate caller-visible state conservatively | `tests/test_type_checker.py` | Covered |
| Dynamic dispatch | Unknown/Any callees invalidate mutable collection arguments and tracked aliases | `tests/test_type_checker.py` | Covered on current candidate |
| Struct fields | Field inference and mutation through instances, parameters, methods and array-selected instances | `tests/test_struct_field_inference.py`, `tests/test_type_checker.py` | Covered |
| Built-in contracts | Runtime registry and static signatures agree on names, arity and sampled return categories | `tests/test_stdlib_signature_contract.py` | Covered |
| Standard-library contracts | Module/member inventory, arity, constants and sampled return categories match runtime | `tests/test_stdlib_signature_contract.py` | Covered |
| Diagnostics | Stable type errors include source locations; recursion exhaustion becomes E5198 | `tests/test_type_checker.py` | Covered |
| Semantic Core ordering | CLI check pipeline runs Semantic Core before TypeChecker and preserves semantic diagnostics; unsupported AST statements and expressions fail closed | `tests/test_cli.py`, `tests/test_semantic.py` (`E5099` for statements/expressions), `tests/test_type_checker.py` (`E5199` for statements/expressions) | Focused regressions added; exact-head CI pending |
| Diagnostics documentation | README, Language Specification, and Type System Design describe the actual static-check pipeline and stable diagnostic codes | `README.md`, `docs/LANGUAGE_SPECIFICATION.md`, `docs/TYPE_SYSTEM_DESIGN.md` | Reviewed and corrected; exact-head CI pending |
| Non-execution guarantee | Type analysis never enters the interpreter execution path | `tests/test_cli.py`: `test_check_command_validates_without_executing`, `test_check_command_never_enters_runtime_execution_path`; `tests/test_semantic.py`: `test_semantic_analysis_does_not_execute_program` | Covered by focused regression tests; broader callback instrumentation remains pending |
| Runtime compatibility | Normal execution behavior and existing examples remain unchanged by opt-in checking | Full regression suite and examples; broader before/after behavior review remains required | Pending final review |
| Platform validation | Full suite and examples execute on Android/Termux using the supported device/runtime configuration | No physical-device run recorded for this candidate | Pending |
| Release integration | Stacked changes are reviewed together and accepted on the intended base branch | PR #40 prerequisite and PR #65 Draft | Pending; do not merge |

## Required release gates

1. Complete the Semantic Core → TypeChecker pipeline audit. CLI ordering has a regression proving Semantic Core diagnostics take precedence over type diagnostics; unsupported statement and expression nodes now have explicit fail-closed diagnostic regressions in both analyzers.
2. Strengthen instrumentation tests proving type analysis does not execute built-ins or external side effects; current CLI tests guard both the runtime entry point and interpreter execution path.
3. Complete the holistic mutable-alias audit for stale provenance after scope exit, rebinding, and dynamic dispatch. New regressions cover replacement-function summaries, captured-alias provenance after source rebinding, removal of function return summaries that reference a replaced binding identity, clearing stale summaries when a function variable is rebound from a factory call/struct field/method call, and nested collection returns through direct parameters, helper forwarding, captured bindings through local aliases, ambiguous parameter paths, and fresh local collections. The latest cleanup test is committed but awaits exact-head CI.
4. Run GitHub Actions on the exact final head across supported Python/OS targets. The new CLI regression tests have been committed but are not yet CI-validated.
5. Run the full unit suite and all `.thx` examples on Android/Termux; record device, Python version, commands, and results.
6. Review compatibility and diagnostics documentation against the implemented behavior. README and Language Specification now describe the full Semantic Core → TypeChecker check pipeline; Type System Design's E5105 description was corrected to match the member diagnostics emitted by the implementation.
7. Obtain explicit approval before merging. This PR must remain Draft until the user authorizes the merge.

## Current CI evidence

The previous code revision `b4ed5ab49bb1b59eaabf03bd844fc9397e06cbf1` passed GitHub Actions Run #222 (ID `50598397231`): Python 3.10/Ubuntu, Python 3.12/Ubuntu, and Python 3.12/Windows; each environment ran 495 unit tests and all 11 `.thx` examples. This is CI evidence only, not Android/Termux validation.


The current candidate adds CLI regressions for Semantic Core-before-TypeChecker diagnostic ordering and for never entering the runtime execution path during `check`. These tests are committed but have not yet been executed by GitHub Actions; do not treat Run #222 as validation of the current candidate.
