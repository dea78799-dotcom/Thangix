# Thangix Playground Architecture

## Product target

A public browser-accessible development environment for Thangix. The architecture is hybrid: a browser runtime for fast, private execution and a server runtime for future managed-compute capabilities.

## Current implementation (Playground v0.1.0)

- Static frontend served from GitHub Pages.
- Editor, example programs, console, local draft persistence, and keyboard shortcut.
- Browser execution runs the existing Python-based Thangix interpreter inside Pyodide (Python compiled to WebAssembly).
- A dedicated worker loads the interpreter modules and executes source through the real Lexer, Parser, and Interpreter.
- Worker timeout and interpreter execution-step limit stop ordinary runaway programs.
- Browser-mode source code is not uploaded to a server.

## Hybrid target architecture

1. Frontend: static web application; editor and console are independent from the execution provider.
2. Browser runtime: Thangix interpreter hosted by Pyodide/WebAssembly in a dedicated Web Worker.
3. Server runtime: versioned HTTP API backed by an isolated execution service. It must use ephemeral containers or equivalent OS-level isolation, deny outbound network access by default, enforce CPU, memory, time and output limits, and never expose host credentials or filesystem.
4. Runtime selection: browser mode is the default. Server mode becomes selectable only after the isolated service passes security tests.
5. Language compatibility: both providers must run the same Thangix interpreter release and conformance test suite.

## Security boundary

The interpreter execution-step limit is a resource guard, not a security sandbox. Do not expose the Python interpreter directly through a public server endpoint. Server-side execution remains disabled until container isolation, resource quotas, request limits, and adversarial tests are implemented.

## Deployment

Configure GitHub Pages to publish from the main branch and repository root. The app is served at /playground/. No Actions workflow is required for the static site.
