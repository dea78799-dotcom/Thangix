# Package Source Compiler Front End v1

## Scope

This stage verifies package file bytes and parses every declared `.thx` source file using the existing Thangix lexer and parser. It validates that every manifest export names a unique top-level declaration in the package entry file.

Supported export declarations are top-level `fn`, `struct`, and `let`. Standard-library imports in the entry file are recorded in source order without duplicates. Other declared package files are syntax-checked but are not linked into the entry module in v1.

## API

`compile_package_sources(manifest, file_contents) -> PackageSourceCompilation`

The result contains package identity, entry path, read-only mapping of source paths to parsed AST blocks, a read-only mapping of exported names to their declaration nodes, and the entry file's top-level standard-library import names.

Before parsing, the compiler front end calls `verify_package_files`. The payload must exactly match the manifest's declared file set, use byte-string contents, satisfy the existing per-file and total size limits, and match each SHA-256 digest.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0620 | Invalid package payload or entry source configuration |
| E0621 | Package file digest mismatch |
| E0622 | Source file is not valid UTF-8 |
| E0623 | Lexer or parser rejected source syntax |
| E0624 | Manifest export does not name a top-level declaration in the entry file |
| E0625 | Duplicate top-level declaration in the entry file |

Source syntax errors retain their file path and line/column when available.

## Explicit non-goals

- No package source is executed.
- No bytecode or native object is emitted.
- No package-to-package import syntax or linker is added.
- No filesystem, network, archive extraction, or persistence is performed.
- No runtime sandbox is claimed.
- No type checking or static name-resolution pass is performed.

The returned AST is an in-memory compiler-front-end artifact. AST nodes are not deep-frozen; callers must treat them as compiler-owned data. Only the result's source and export mappings are read-only.

## Verification

Focused tests cover valid source parsing, standard-library import recording, supported export declarations, missing exports, duplicate declarations, syntax errors with source locations, invalid UTF-8, digest mismatches, exact payload membership, entry extension checks, and read-only result mappings.

The full GitHub Actions matrix is required before this PR is considered verified.
