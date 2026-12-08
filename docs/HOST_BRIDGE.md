# Thangix Host Bridge

## Purpose

The Host Bridge is the only supported boundary between a Thangix program and the application that embeds the interpreter. It lets a trusted host provide platform features without giving Thangix arbitrary Python access.

The first API surface consists of two standard modules:

- `web`: creates and updates local HTML, CSS, and JavaScript content.
- `gui`: creates native windows and controls, and can embed a `web` application.

## Trust boundary

The Python `HostBridge` receives an adapter object with one method:

`invoke(operation, payload)`

The bridge itself exposes only a fixed operation allowlist. The adapter must not interpret arbitrary operation names or treat payload strings as privileged commands. It must return only null, booleans, finite numbers, strings, arrays, or string-keyed objects.

Capabilities are granted when the embedding application constructs the bridge:

- `web.content`
- `web.script` (also required by `web.set_html`, because HTML may embed executable scripts)
- `gui.window`

No capability is granted implicitly. JavaScript execution requires `web.script` even when HTML and CSS are available. Android or browser hosts should request only the capabilities required by the current application and should present user-facing permission explanations when appropriate.

## WebView requirements

The `web` API accepts local HTML, CSS, and JavaScript source. It intentionally has no `navigate(url)`, arbitrary URL loader, or remote package loader.

A production adapter must:

1. Load content from an isolated local origin.
2. Block untrusted top-level navigation and remote content by default.
3. Avoid exposing privileged native objects or generic RPC endpoints to page JavaScript.
4. Disable file access and cross-origin file access.
5. Keep JavaScript disabled unless the application receives `web.script`.
6. Bound page memory, event payloads, and lifetime; close resources when the page closes.

CSP and origin enforcement must be applied by the platform adapter, not assumed from HTML string validation.

## GUI requirements

The GUI API uses opaque window handles and stable widget IDs. Controls are created through fixed methods and report user interaction as bounded event objects. The current language has no callback/lambda syntax, so the initial API uses `next_event()` and bounded `wait_event()` rather than inventing callback semantics.

A platform adapter must map the same operations to the target UI toolkit. Android should use a Kotlin/Android implementation; a browser host should use DOM elements and browser events. The Thangix runtime does not itself render native windows.

## Example

```thangix
import web
import gui

let page = web.create("Thangix")
web.set_html(page, "<main id='app'>Hello from Thangix</main>")
web.set_css(page, "body { font-family: sans-serif; }")
web.set_javascript(page, "document.title = 'Thangix';")

let window = gui.create_window("My application", 900, 600)
gui.label(window, "heading", "Welcome")
gui.button(window, "save", "Save")
gui.webview(window, "content", page)
gui.show(window)

let event = gui.wait_event(window, 10000)
if event != null {
    print(event["type"])
}
```

## Current implementation status

The repository implementation provides the language-facing API, capability checks, opaque-handle validation, adapter result validation, and fake-adapter tests. It does not include an Android renderer, a desktop renderer, a browser renderer, a web server, a JavaScript engine, or a package manager. Those are separate platform/runtime projects and must be implemented and verified before claiming that a GUI is visible on a real device.
