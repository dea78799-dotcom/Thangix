# Thangix GUI Host Bridge v1

Status: Gate 1 runtime foundation and a Tkinter desktop adapter are implemented. Automated tests use a fake toolkit; real-display verification remains pending. Android and Termux backends are not included.

## 1. Goals

- Give Thangix programs a stable, toolkit-independent API for desktop and mobile user interfaces.
- Keep platform-specific UI code outside the language runtime.
- Support windows, text labels, buttons, click handlers, and a controlled event loop.
- Keep the VM as the default execution engine. GUI support must not require native-code execution.
- Make headless environments fail with an actionable diagnostic rather than hanging or silently pretending to display a window.

## 2. Non-goals for v1

- Layout designer, CSS engine, arbitrary HTML, embedded browser, GPU rendering, animation timeline, accessibility inspector, or remote UI hosting.
- Arbitrary OS command execution, filesystem browsing, clipboard access, screen capture, or network access.
- A promise that every backend is available on every platform. Termux/Android requires a separately implemented and tested native host adapter.

## 3. Proposed Thangix API

The following source-level API is implemented when the embedding host injects a `GUIProvider`.

```thangix
import gui

let window = gui.window("Thangix", 480, 360)
fn close_window() {
    gui.close(window)
}
gui.label(window, "Welcome to Thangix")
gui.button(window, "Close", close_window)
gui.show(window)
gui.run(window)
```

### Functions

- `gui.window(title, width, height)`: creates a window and returns an opaque window handle.
- `gui.label(window, text)`: adds a non-editable text label.
- `gui.button(window, text, handler)`: adds a button, registers a declared zero-argument Thangix function, and returns an opaque widget handle. The host queues click events; callbacks execute on the interpreter thread, never on a toolkit worker thread.
- `gui.show(window)`: makes the window visible.
- `gui.close(window)`: closes the window and invalidates its child widget handles.
- `gui.run(window)`: enters the host event loop and returns after the window closes.

Callback handlers must be declared zero-argument functions and passed by name. `gui.run` polls the provider until it reports that the window has closed. The API requires an injected host provider; the CLI's `--gui` option injects the Tkinter provider.

## 4. Host-provider boundary

The interpreter receives an optional GUI provider from its embedding host, similar to the existing host-injected language translation provider. Thangix source code cannot import Python modules or construct a provider.

The provider contract exposes only the operations required by the API:
- create and close a window;
- add a label or button;
- register a callback token;
- show a window and block while pumping events until the window closes; `poll_events` returns an empty sequence only after close;
- deliver click events to the interpreter's callback queue.

The provider owns toolkit objects. The interpreter sees opaque integer handles only. Handles are scoped to one interpreter instance and must not be reusable across instances.

## 5. Backend strategy

| Platform | Adapter strategy | Availability |
|---|---|---|
| Windows / Linux / macOS | Optional Tkinter desktop adapter behind the provider interface | Implemented; real-display verification pending |
| Android | Native Android host bridge; no direct Tkinter assumption | Separate milestone |
| Termux | Report unavailable until an Android/Termux-compatible host is connected | Explicitly unsupported initially |
| Headless CI | Deterministic fake provider for tests; no real display required | Test-only |

The language runtime must not import a GUI toolkit at module import time. The Tk adapter imports Tkinter lazily when the first window is created. A missing toolkit or graphical display must not break non-GUI Thangix programs; GUI use returns `E3016`.

## 6. Resource and safety limits

Enforced limits:
- at most 8 windows per interpreter;
- at most 128 widgets per window;
- width and height from 100 to 4096 logical pixels;
- window title up to 128 Unicode code points;
- label/button text up to 4096 Unicode code points;
- each provider event batch is limited to 256 events; the provider must also bound its internal pending-event queue;
- callbacks run serially under the interpreter's existing execution and call-depth limits.

The provider must validate handles and reject operations on closed windows. Closing a window invalidates all child widget handles. Provider exceptions must be converted to stable Thangix diagnostics without leaking Python tracebacks or toolkit internals.

## 7. Event and lifecycle semantics

- GUI calls are synchronous from the Thangix program's perspective.
- Toolkit callbacks may only enqueue events; they must not directly call interpreter internals from another thread.
- The interpreter drains queued events at documented safe points.
- Callback exceptions become normal Thangix runtime diagnostics and trigger orderly window shutdown.
- Any windows still open when the interpreter exits are closed on a best-effort basis.
- `gui.run` must terminate when the window is closed and must not leave background threads behind.
- A program with no configured provider receives a deterministic `GUI provider is not configured` error.

## 8. Diagnostics

- `E3016`: GUI provider is unavailable or not configured, including a missing Tk installation or graphical display.
- `E3017`: invalid, stale, or foreign GUI handle.
- `E3018`: invalid dimensions, text length, or resource limit.
- `E3019`: provider operation failed.
- `E3020`: invalid event handler or callback failure.

## 9. Test plan

The test suite covers:
1. Importing `gui` without a provider remains safe; calling a GUI function fails deterministically.
2. The fake provider receives the expected window, label, and button configuration.
3. Handles are scoped to one interpreter and invalidated on close.
4. Invalid dimensions and oversized text are rejected before reaching the provider.
5. Click callbacks execute on the interpreter thread in event order.
6. Callback exceptions produce a Thangix diagnostic and close resources.
7. The event loop exits cleanly on close.
8. Existing non-GUI CLI programs continue to run without a GUI dependency.

Run focused tests first, then the full test suite on the repository's supported Python matrix. Real desktop and Android adapters require separate runtime verification.

## 10. Delivery gates

- Gate 0: approve API names, callback semantics, limits, and provider boundary.
- Gate 1: provider contract, interpreter injection, callback dispatch, bounded resources, diagnostics, and deterministic fake-provider tests are implemented. No real GUI backend is included.
- Gate 2: implement one desktop adapter, add automated toolkit-contract tests, and verify it on a real display. The implementation and automated tests are present; real-display verification remains open.
- Gate 3: implement Android host bridge and verify on a physical Android device.
- Gate 4: add the Christmas-tree GUI example only after a real backend passes runtime tests.

No gate authorizes arbitrary native code execution. VM remains the default.
