# Thangix v0.8 Runtime Module System

## Status

The v0.8 runtime module executor is implemented in `thangix/v08/module_runtime.py`. It runs a checked module graph in dependency order, creates one isolated environment per module, binds only explicitly imported exports, and shares one execution budget across the program run. Module environments are created once per `ModuleRuntime.run()` invocation; a new runtime instance starts with a fresh cache.

The v0.8 runtime currently supports the AST constructs accepted by the v0.8 parser and type checker: typed functions, records, variables/constants, assignments, conditionals, loops, returns, arrays, indexing, record fields, arithmetic, comparisons, `output()`, and `range()`. It is an interpreter, not bytecode or native compilation. The v0.7 runtime and CLI remain unchanged.

## Runtime invariants

- Every module gets a distinct environment.
- Dependencies initialize before importers.
- Each graph node is initialized once per run, including shared dependencies in a diamond graph.
- Importers receive only the names listed in their `use` declaration and only when those declarations are exported.
- Imported functions retain the environment of their defining module.
- Output and the execution-step budget are shared across all modules.
- Runtime diagnostics identify the module whose function was executing.

## Current scope

The executor is an initial v0.8 interpreter. It does not yet provide a bytecode VM, native backend, package registry, remote imports, or an integrated CLI command.
