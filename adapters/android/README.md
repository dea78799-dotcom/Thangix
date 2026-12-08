# Thangix Android Host Adapter

This is an Android library module implementing the operation protocol used by
`thangix.host_bridge.HostBridge`. It is intentionally separate from the Python
interpreter: the interpreter does not import Android classes or gain direct
access to the Android process.

## Current scope

- Native Android dialog windows with labels, buttons, and text inputs.
- Embedded Android WebView for local HTML/CSS/JavaScript content.
- Opaque host handles and a fixed operation allowlist.
- Independent capability checks in Kotlin, in addition to the Python HostBridge.
- Bounded event queues and a maximum 30-second event wait.
- WebView file/content access disabled, no JavaScript interfaces, remote
  navigation and remote resource requests blocked, and a restrictive CSP.

The adapter does not start a server, install packages, expose a shell, or grant
Thangix arbitrary filesystem/network access. A WebView is not treated as a
security sandbox.

## Build and test

From the repository root, with JDK 17, Android SDK platform 35, and Gradle 8.9:

```sh
gradle --no-daemon -p adapters/android :adapter:assembleDebug :adapter:testDebugUnitTest
```

GitHub Actions runs the same build and JVM contract tests when this directory
changes. This validates compilation; it does not replace testing on a physical
Android device.

## Embedding protocol

Create the host from an Android `Activity`, granting only the capabilities the
application needs:

```kotlin
val host = ThangixAndroidHost(
    activity = this,
    capabilities = setOf("gui.window", "web.content")
)
```

The Java/Kotlin entry point is:

```kotlin
host.invokeJson(operation: String, payloadJson: String): String
```

It accepts the operation names and JSON payload fields below. The return value
is a JSON-encoded scalar, object, or `null`.

| Operation | Payload fields |
|---|---|
| `web.create` | `title` |
| `web.set_html` | `app`, `html` |
| `web.set_css` | `app`, `css` |
| `web.set_javascript` | `app`, `javascript` |
| `web.show`, `web.close`, `web.next_event` | `app` |
| `gui.create_window` | `title`, `width`, `height` |
| `gui.add_label` | `window`, `widget_id`, `text` |
| `gui.add_button` | `window`, `widget_id`, `label` |
| `gui.add_text_input` | `window`, `widget_id`, `placeholder` |
| `gui.add_webview` | `window`, `widget_id`, `app` |
| `gui.set_text` | `window`, `widget_id`, `text` |
| `gui.set_enabled` | `window`, `widget_id`, `enabled` |
| `gui.show`, `gui.close`, `gui.next_event` | `window` |
| `gui.wait_event` | `window`, `timeout_ms` |

The companion module `python/thangix_android_adapter.py` implements the
`invoke(operation, payload)` method expected by `HostBridge`. Bundle that
directory as a Python source root in the Android app, then pass the Kotlin host
object into Python (for example through Chaquopy):

```python
from thangix.host_bridge import HostBridge
from thangix_android_adapter import AndroidJsonHostAdapter

bridge = HostBridge(
    AndroidJsonHostAdapter(android_host),
    capabilities={"gui.window", "web.content"},
)
```

The Activity-owned host must be created on the Android UI lifecycle; run the
Thangix interpreter on a worker thread. In particular, `gui.wait_event` must
never run on the UI thread. The Python adapter serializes only JSON-compatible
payloads and validates the returned JSON; HostBridge performs its existing
deeper value and capability checks as a second layer.

## Security and lifecycle constraints

- Grant `web.script` only when page JavaScript is needed. It is required for
  `web.set_html` because HTML can contain executable script elements.
- HTML, CSS, and JavaScript input are length-bounded. Event queues retain at most
  256 entries and discard the oldest event when full.
- The WebView has file and content access disabled, DOM storage disabled,
  multiple windows disabled, and no native JavaScript interface.
- The CSP is inserted at the beginning of the document head, before page content.
  Remote navigation and remote subresource requests are blocked.
- Close windows and web apps when the owning application screen is destroyed.
- Do not pass untrusted operation names or grant capabilities based on content
  supplied by a Thangix program.

## Not yet verified

The library and Python JSON adapter are not yet integrated into a complete
Android application or packaged Python runtime. The application still needs
to create the Activity-owned host, pass it into the Python runtime, and call
`closeAll()` during Activity teardown. CI compilation and protocol tests are
not evidence of runtime correctness on Android devices; device testing remains
a separate release gate.
