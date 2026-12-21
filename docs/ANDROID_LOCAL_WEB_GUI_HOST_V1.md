# Thangix Android Local Web GUI Host v1

Status: Architecture proposal only. No Android adapter, local HTTP server, browser UI, or CLI flag is implemented by this document.

## 1. Decision

Use the Android device's existing browser as the first mobile GUI host for Thangix programs running in Termux.

The adapter will implement the existing `GUIProvider` contract and render a small, locally served HTML/CSS/JavaScript interface. The Python interpreter remains the owner of language execution and callback dispatch. The browser is only a presentation and input surface.

This is a browser-hosted Android GUI, not a native Android Activity, Android SDK application, WebView embedding, or Tkinter port. It avoids requiring a laptop, Android Studio, a new native application, or a third-party Python GUI toolkit.

## 2. User flow

1. The user runs an opt-in command in Termux, for example `python -m thangix --gui-web examples/gui_basic.thx`.
2. Thangix starts a loopback-only server and prints a local URL.
3. The user opens that URL in the Android browser.
4. The browser renders the window and sends user input to the local host.
5. The interpreter receives bounded events and invokes Thangix callbacks on its own thread.
6. Closing the browser UI ends the GUI event loop; interpreter shutdown still performs best-effort provider cleanup.

The command must never silently open a remote website or expose the GUI server to the LAN.

## 3. Architecture

```text
Thangix source (.thx)
        |
        v
Interpreter + GUIHostModule
        |
        v
GUIProvider interface
        |
        v
AndroidLocalWebGUIProvider
        |
        +---- interpreter thread: create/show/close/poll
        |
        +---- bounded event queue
        |
        +---- loopback HTTP server thread
                    |
                    v
             Android browser
             HTML / CSS / JS
```

- The provider implements `create_window`, `add_label`, `add_button`, `show_window`, `close_window`, and `poll_events`.
- Use one standard-library `HTTPServer` loop on a dedicated host thread; do not create an unbounded request-thread pool. Keep request handlers short and non-blocking.
- The HTTP server thread may validate requests, read a bounded immutable presentation snapshot, and enqueue immutable GUI events only. It must never call the interpreter, evaluate Thangix code, or execute callbacks.
- Protect shared presentation state and session lifecycle with a small lock. Never hold that lock while waiting for user input, waiting on the event queue, or executing a callback.
- The interpreter thread drains the queue and dispatches callbacks, preserving the existing thread-affinity contract.
- The first version supports one active browser window per provider instance. Multi-window support is deferred until lifecycle and routing semantics are proven.
- The existing VM remains the only execution engine. No native object loading, JIT, subprocess execution, or dynamic code evaluation is involved.

## 4. Local transport and browser security

The server must enforce all of the following:

- Bind only to IPv4 loopback `127.0.0.1`; never bind to `0.0.0.0`, a Wi-Fi address, or a public interface.
- Select an available ephemeral port. Do not assume a fixed port is free.
- Generate a cryptographically random per-session token with the operating system CSPRNG.
- Keep the token out of logs, diagnostics, URLs sent to external sites, and persistent files. Prefer delivering it to the page in a URL fragment and requiring it in a custom request header.
- Accept state-changing requests only from the exact local origin and with a valid session token. Reject missing, malformed, or mismatched Origin/Host values.
- Do not enable CORS. Do not serve arbitrary filesystem paths, user-supplied files, or arbitrary URLs.
- Use fixed routes and methods only; reject unknown routes and methods.
- Limit request body size, header size where supported, event rate, queued events, and response size.
- Use response headers including a restrictive Content-Security-Policy, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.
- Render all user-provided labels and button text with DOM `textContent`; never interpolate them into HTML or execute them as JavaScript.
- Do not load remote scripts, fonts, stylesheets, analytics, images, or other third-party resources.
- Return generic bounded errors. Never expose Python tracebacks, local paths, environment variables, or session secrets to the browser.
- Shut down the server and invalidate the session token when the interpreter exits, including exceptional exits.

The loopback binding reduces network exposure but is not a complete security boundary against other applications running on the same device. The token, Origin checks, strict route handling, bounded input, and short session lifetime are all required.

## 5. Browser protocol

The exact route names may be finalized during implementation, but the protocol should remain minimal:

- `GET /`: serves the single-page GUI shell.
- `POST /api/events`: accepts a small, schema-validated event such as a button click or explicit close request.
- `GET /api/state`: returns only the bounded presentation state needed to render the current window.
- Optional heartbeat: indicates that the browser page is still active so the host can detect a tab that was closed without delivering its close event.

The browser must not submit source code for evaluation. The only accepted actions are the GUI operations represented by the provider contract.

Use short, bounded polling at a modest interval (initial target: 500 ms) for presentation-state updates; send user actions as small POST requests. Do not use long-polling on the single-threaded HTTP server, create an unbounded stream, WebSocket server, background worker pool, or high-frequency busy loop. The browser should back off when idle and stop polling after close.

The first implementation should avoid a complicated bidirectional event protocol. Prefer a small request/response contract that can be tested deterministically.

## 6. Resource and lifecycle limits

Initial limits should be no broader than the existing GUI contract:

- One active browser window.
- At most 128 widgets.
- Title up to 128 Unicode code points.
- Label/button text up to 4096 Unicode code points.
- At most 256 queued events; overflow fails closed and terminates the affected GUI session.
- Bound each HTTP request and response body to a small fixed size.
- Bound the event rate and reject repeated malformed requests.
- No arbitrary file access, clipboard, camera, microphone, contacts, location, or notification permissions.
- No persistent browser storage or persistent session state.

The provider must handle browser refresh, back navigation, duplicate requests, stale tokens, server shutdown, interpreter exceptions, and queue overflow. A disconnected page must not leave a Python server thread running indefinitely. Heartbeat timeout values should be configurable constants with tests, not user-controlled unbounded values.

## 7. Error behavior

Reuse the existing GUI diagnostics where possible:

- `E3016`: browser host is unavailable or cannot bind to loopback.
- `E3017`: stale, foreign, or invalid GUI handle.
- `E3018`: unsupported window count, invalid input, or resource limit.
- `E3019`: local host/provider operation failed.
- `E3020`: invalid event or callback failure.

Diagnostics must not include the session token, request headers, local absolute paths, or raw exception details.

## 8. Test plan

Tests must be written before the provider implementation and run in GitHub Actions without requiring an Android device or a real browser.

1. Provider contract: create, label, button, show, poll, close.
2. Loopback binding: reject non-loopback bind addresses and prove the selected server address is loopback.
3. Authentication: reject missing, incorrect, expired, and cross-session tokens.
4. Origin/Host validation: reject foreign and absent origins for state-changing requests.
5. Routing: reject unknown paths, unsupported methods, traversal strings, and oversized bodies.
6. Queue behavior: preserve event order, enforce the 256-event limit, and fail closed on overflow.
7. Thread safety: HTTP handlers only enqueue events; callbacks execute on the interpreter thread.
8. Lifecycle: browser close, heartbeat timeout, interpreter normal exit, and exceptional exit all stop the server and invalidate the session.
9. Rendering safety: user-provided text is inserted as text, not HTML; no remote assets or executable user content.
10. Regression: all existing CLI, GUI runtime, and non-GUI tests continue to pass on Python 3.10/Linux, Python 3.12/Linux, and Python 3.12/Windows.

## 9. Device verification

After CI passes, verify on an actual Android device with Termux and a browser:

- Start the provider from Termux.
- Open the printed loopback URL in the browser.
- Confirm the page loads and controls render.
- Trigger a button and confirm the Thangix callback runs once.
- Close the page and confirm the interpreter exits cleanly.
- Confirm the service is no longer listening after exit.
- Confirm a second device on the same Wi-Fi cannot connect.

Do not treat desktop Tkinter tests or fake-provider CI as proof of Android browser behavior.

## 10. Delivery gates

- Gate A — Architecture: this proposal reviewed; no runtime change.
- Gate B — Protocol tests: tests demonstrate authentication, origin checks, loopback-only binding, bounded requests, event queue behavior, and shutdown. They must fail before implementation.
- Gate C — Provider implementation: local server, static browser UI, and interpreter-thread event dispatch; no native Android dependency.
- Gate D — CI: all supported matrix jobs pass on the exact commit.
- Gate E — Android device verification: manual end-to-end test on Termux + browser.

The adapter must remain opt-in. Tkinter desktop support remains separate. If the local-browser model proves unsuitable, do not silently expand permissions or expose a network listener; revisit the host architecture first.
