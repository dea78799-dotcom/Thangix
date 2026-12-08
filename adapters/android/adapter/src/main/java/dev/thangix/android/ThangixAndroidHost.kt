package dev.thangix.android

import android.app.Activity
import android.app.Dialog
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.view.View
import android.view.ViewGroup
import android.view.Window
import android.view.WindowManager
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingDeque
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference
import java.util.concurrent.ConcurrentHashMap

/**
 * Android implementation of the Thangix host-operation protocol.
 * invokeJson should be called from a worker thread, not the Android UI thread,
 * when an operation can wait for UI dispatch or user events.
 */
class ThangixAndroidHost(
    private val activity: Activity,
    capabilities: Set<String> = emptySet()
) {
    private data class WebState(
        val title: String,
        var html: String = "<!doctype html><html><head></head><body></body></html>",
        var css: String = "",
        var javascript: String = "",
        val events: LinkedBlockingDeque<JSONObject> = LinkedBlockingDeque(EVENT_CAPACITY),
        val views: MutableList<WebView> = mutableListOf(),
        var dialog: Dialog? = null
    )

    private data class WindowState(
        val dialog: Dialog,
        val root: LinearLayout,
        val width: Int,
        val height: Int,
        val widgets: MutableMap<String, View> = mutableMapOf(),
        val events: LinkedBlockingDeque<JSONObject> = LinkedBlockingDeque(EVENT_CAPACITY)
    )

    private val granted = capabilities.toSet()
    private val handles = AtomicLong(1)
    private val webApps = ConcurrentHashMap<String, WebState>()
    private val windows = ConcurrentHashMap<String, WindowState>()

    init {
        require(granted.all { it in ALLOWED_CAPABILITIES }) { "Unknown Thangix host capability" }
    }

    /** Accepts one allowlisted operation and a JSON object; returns a JSON value. */
    fun invokeJson(operation: String, payloadJson: String): String {
        require(operation in OPERATIONS) { "Unsupported Thangix host operation" }
        val required = requiredCapabilities(operation)!!
        require(granted.containsAll(required)) { "Required host capability is not granted" }
        require(payloadJson.length <= MAX_PAYLOAD_CHARS) { "Host payload exceeds size limit" }
        val payload = JSONObject(payloadJson)

        val result = when (operation) {
            "gui.next_event", "web.next_event" -> nextEvent(operation, payload)
            "gui.wait_event" -> {
                check(android.os.Looper.myLooper() != android.os.Looper.getMainLooper()) {
                    "gui.wait_event must not block the Android UI thread"
                }
                waitEvent(payload)
            }
            else -> onUiThread { dispatch(operation, payload) }
        }
        return when (result) {
            null -> "null"
            is JSONObject, is JSONArray -> result.toString()
            else -> JSONObject.wrap(result).toString()
        }
    }

    private fun dispatch(operation: String, p: JSONObject): Any? = when (operation) {
        "web.create" -> {
            val id = newHandle("web")
            webApps[id] = WebState(boundedString(p, "title", 200))
            id
        }
        "web.set_html" -> updateWeb(p, "html") { state, value -> state.html = value }
        "web.set_css" -> updateWeb(p, "css") { state, value -> state.css = value }
        "web.set_javascript" -> updateWeb(p, "javascript") { state, value -> state.javascript = value }
        "web.show" -> {
            val state = webState(p)
            state.dialog?.dismiss()
            val dialog = Dialog(activity)
            dialog.setTitle(state.title)
            dialog.setContentView(createWebView(state))
            dialog.setOnDismissListener { state.dialog = null }
            state.dialog = dialog
            dialog.show()
            sizeDialog(dialog, 0, 0)
            true
        }
        "web.close" -> {
            val id = requiredString(p, "app")
            val state = webApps.remove(id) ?: error("Unknown web application")
            state.dialog?.dismiss()
            state.views.forEach { view ->
                (view.parent as? ViewGroup)?.removeView(view)
                view.stopLoading()
                view.destroy()
            }
            state.views.clear()
            true
        }
        "gui.create_window" -> createWindow(p)
        "gui.add_label" -> addLabel(p)
        "gui.add_button" -> addButton(p)
        "gui.add_text_input" -> addTextInput(p)
        "gui.add_webview" -> addWebView(p)
        "gui.set_text" -> setText(p)
        "gui.set_enabled" -> setEnabled(p)
        "gui.show" -> showWindow(p)
        "gui.close" -> closeWindow(p)
        else -> error("Unsupported operation")
    }

    private fun updateWeb(p: JSONObject, field: String, update: (WebState, String) -> Unit): Boolean {
        val state = webState(p)
        val value = boundedString(p, field, MAX_CONTENT_CHARS)
        update(state, value)
        state.views.toList().forEach { it.loadDataWithBaseURL(LOCAL_ORIGIN, buildDocument(state), "text/html", "UTF-8", null) }
        return true
    }

    private fun webState(p: JSONObject): WebState {
        val id = requiredString(p, "app")
        return webApps[id] ?: error("Unknown web application")
    }

    private fun createWindow(p: JSONObject): String {
        val title = boundedString(p, "title", 200)
        val width = p.getInt("width")
        val height = p.getInt("height")
        require(width in 1..4096 && height in 1..4096) { "Window dimensions must be 1-4096 dp" }
        val dialog = Dialog(activity)
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE)
        val root = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(16))
            setBackgroundColor(Color.WHITE)
        }
        val heading = TextView(activity).apply {
            text = title
            textSize = 20f
            setTextColor(Color.BLACK)
            setPadding(0, 0, 0, dp(12))
        }
        root.addView(heading, matchWrap())
        dialog.setContentView(root)
        val id = newHandle("window")
        windows[id] = WindowState(dialog, root, width, height)
        dialog.setOnDismissListener { windows.remove(id) }
        return id
    }

    private fun addLabel(p: JSONObject): Boolean {
        val state = window(p)
        val id = widgetId(p)
        require(!state.widgets.containsKey(id)) { "Duplicate widget id" }
        val label = TextView(activity).apply {
            text = boundedString(p, "text", MAX_TEXT_CHARS)
            setTextColor(Color.BLACK)
            textSize = 16f
            setPadding(0, dp(8), 0, dp(8))
        }
        state.widgets[id] = label
        state.root.addView(label, matchWrap())
        return true
    }

    private fun addButton(p: JSONObject): Boolean {
        val state = window(p)
        val id = widgetId(p)
        require(!state.widgets.containsKey(id)) { "Duplicate widget id" }
        val button = Button(activity).apply {
            text = boundedString(p, "label", MAX_TEXT_CHARS)
            setOnClickListener { enqueue(state.events, event("click", id)) }
        }
        state.widgets[id] = button
        state.root.addView(button, matchWrap())
        return true
    }

    private fun addTextInput(p: JSONObject): Boolean {
        val state = window(p)
        val id = widgetId(p)
        require(!state.widgets.containsKey(id)) { "Duplicate widget id" }
        val input = EditText(activity).apply {
            hint = boundedString(p, "placeholder", MAX_TEXT_CHARS)
            setSingleLine(true)
            addTextChangedListener(SimpleTextWatcher { value ->
                enqueue(state.events, event("text_change", id).put("value", value.take(MAX_TEXT_CHARS)))
            })
        }
        state.widgets[id] = input
        state.root.addView(input, matchWrap())
        return true
    }

    private fun addWebView(p: JSONObject): Boolean {
        val state = window(p)
        val id = widgetId(p)
        require(!state.widgets.containsKey(id)) { "Duplicate widget id" }
        val appId = requiredString(p, "app")
        val page = webApps[appId] ?: error("Unknown web application")
        val view = createWebView(page)
        state.widgets[id] = view
        state.root.addView(view, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(320)))
        return true
    }

    private fun createWebView(state: WebState): WebView {
        val view = WebView(activity).apply {
            setBackgroundColor(Color.WHITE)
            settings.javaScriptEnabled = "web.script" in granted
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.domStorageEnabled = false
            settings.javaScriptCanOpenWindowsAutomatically = false
            settings.setSupportMultipleWindows(false)
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
                    !request.url.toString().startsWith(LOCAL_ORIGIN)

                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                    if (request.url.toString().startsWith(LOCAL_ORIGIN)) return null
                    return WebResourceResponse(
                        "text/plain", "UTF-8", 403, "Blocked by local-content policy",
                        mapOf("Cache-Control" to "no-store"), ByteArrayInputStream(ByteArray(0))
                    )
                }

                override fun onPageFinished(view: WebView, url: String) {
                    enqueue(state.events, event("page_finished", "web"))
                }
            }
        }
        state.views.add(view)
        view.loadDataWithBaseURL(LOCAL_ORIGIN, buildDocument(state), "text/html", "UTF-8", null)
        return view
    }

    private fun buildDocument(state: WebState): String {
        val scriptPolicy = if ("web.script" in granted) "'unsafe-inline'" else "'none'"
        val csp = "<meta http-equiv=\\"Content-Security-Policy\\" content=\\"default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src " +
            scriptPolicy + "; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'; frame-src 'none'\\">"
        val style = "<style>" + state.css.replace("</style", "<\\\\/style", ignoreCase = true) + "</style>"
        val script = if ("web.script" in granted && state.javascript.isNotEmpty()) {
            "<script>" + state.javascript.replace("</script", "<\\\\/script", ignoreCase = true) + "</script>"
        } else ""
        val additions = csp + style + script
        val html = state.html
        val headStart = Regex("<head(?:\\s[^>]*)?>", RegexOption.IGNORE_CASE)
        val match = headStart.find(html)
        return if (match != null) {
            val insertAt = match.range.last + 1
            html.substring(0, insertAt) + additions + html.substring(insertAt)
        } else {
            "<!doctype html><html><head>" + additions + "</head><body>" + html + "</body></html>"
        }
    }

    private fun setText(p: JSONObject): Boolean {
        val state = window(p)
        val view = state.widgets[widgetId(p)] ?: error("Unknown widget id")
        val value = boundedString(p, "text", MAX_TEXT_CHARS)
        require(view is TextView) { "Widget does not support text updates" }
        view.text = value
        return true
    }

    private fun setEnabled(p: JSONObject): Boolean {
        val state = window(p)
        val view = state.widgets[widgetId(p)] ?: error("Unknown widget id")
        view.isEnabled = p.getBoolean("enabled")
        return true
    }

    private fun showWindow(p: JSONObject): Boolean {
        val state = window(p)
        state.dialog.show()
        sizeDialog(state.dialog, state.width, state.height)
        return true
    }

    private fun closeWindow(p: JSONObject): Boolean {
        val id = requiredString(p, "window")
        val state = windows.remove(id) ?: error("Unknown GUI window")
        state.dialog.dismiss()
        state.widgets.values.filterIsInstance<WebView>().forEach { releaseWebView(it) }
        return true
    }

    /** Release all native UI resources when the owning Activity is destroyed. */
    fun closeAll() {
        onUiThread {
            windows.values.toList().forEach { state ->
                state.dialog.dismiss()
                state.widgets.values.filterIsInstance<WebView>().forEach { releaseWebView(it) }
            }
            windows.clear()
            webApps.values.toList().forEach { state ->
                state.dialog?.dismiss()
                state.views.toList().forEach { releaseWebView(it) }
            }
            webApps.clear()
        }
    }

    private fun releaseWebView(view: WebView) {
        (view.parent as? ViewGroup)?.removeView(view)
        view.stopLoading()
        view.destroy()
        webApps.values.forEach { it.views.remove(view) }
        windows.values.forEach { state ->
            state.widgets.entries.removeAll { it.value === view }
        }
    }

    private fun nextEvent(operation: String, p: JSONObject): JSONObject? {
        val id = if (operation == "gui.next_event") requiredString(p, "window") else requiredString(p, "app")
        val queue = if (operation == "gui.next_event") windows[id]?.events else webApps[id]?.events
        return (queue ?: error("Unknown event source")).pollFirst()
    }

    private fun waitEvent(p: JSONObject): JSONObject? {
        val id = requiredString(p, "window")
        val timeout = p.getInt("timeout_ms")
        require(timeout in 0..MAX_WAIT_MS) { "Event timeout must be 0-30000 ms" }
        val queue = windows[id]?.events ?: error("Unknown GUI window")
        return queue.pollFirst(timeout.toLong(), TimeUnit.MILLISECONDS)
    }

    private fun window(p: JSONObject): WindowState {
        val id = requiredString(p, "window")
        return windows[id] ?: error("Unknown GUI window")
    }

    private fun widgetId(p: JSONObject): String {
        val id = requiredString(p, "widget_id")
        require(id.length in 1..64 && id.matches(Regex("[A-Za-z][A-Za-z0-9_.:-]*"))) {
            "Widget id must be a 1-64 character ASCII identifier"
        }
        return id
    }

    private fun requiredString(p: JSONObject, key: String): String {
        require(p.has(key) && !p.isNull(key)) { "Missing field: " + key }
        return p.getString(key)
    }

    private fun boundedString(p: JSONObject, key: String, max: Int): String {
        val value = requiredString(p, key)
        require(value.length <= max) { key + " exceeds its length limit" }
        return value
    }

    private fun newHandle(kind: String): String = kind + "-" + handles.getAndIncrement()

    private fun event(type: String, id: String): JSONObject =
        JSONObject().put("type", type).put("id", id)

    private fun enqueue(queue: LinkedBlockingDeque<JSONObject>, value: JSONObject) {
        if (!queue.offerLast(value)) {
            queue.pollFirst()
            queue.offerLast(value)
        }
    }

    private fun matchWrap() = LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT,
        ViewGroup.LayoutParams.WRAP_CONTENT
    )

    private fun dp(value: Int): Int = (value * activity.resources.displayMetrics.density).toInt()

    private fun sizeDialog(dialog: Dialog, width: Int, height: Int) {
        dialog.window?.setBackgroundDrawable(ColorDrawable(Color.WHITE))
        val params = WindowManager.LayoutParams().apply {
            dialog.window?.attributes?.let { copyFrom(it) }
            this.width = if (width == 0) WindowManager.LayoutParams.MATCH_PARENT else dp(width)
            this.height = if (height == 0) WindowManager.LayoutParams.MATCH_PARENT else dp(height)
        }
        dialog.window?.attributes = params
    }

    private fun <T> onUiThread(block: () -> T): T {
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) return block()
        val latch = CountDownLatch(1)
        val result = AtomicReference<T>()
        val failure = AtomicReference<Throwable>()
        activity.runOnUiThread {
            try {
                result.set(block())
            } catch (error: Throwable) {
                failure.set(error)
            } finally {
                latch.countDown()
            }
        }
        check(latch.await(UI_DISPATCH_TIMEOUT_MS, TimeUnit.MILLISECONDS)) { "Android UI dispatch timed out" }
        failure.get()?.let { throw IllegalStateException(it.message ?: "Android host operation failed") }
        return result.get()
    }

    companion object {
        const val LOCAL_ORIGIN = "https://appassets.androidplatform.net/"
        private const val MAX_PAYLOAD_CHARS = 1_100_000
        private const val MAX_CONTENT_CHARS = 1_000_000
        private const val MAX_TEXT_CHARS = 16_384
        private const val EVENT_CAPACITY = 256
        private const val MAX_WAIT_MS = 30_000
        private const val UI_DISPATCH_TIMEOUT_MS = 10_000L

        val ALLOWED_CAPABILITIES = setOf("web.content", "web.script", "gui.window")

        val OPERATIONS = setOf(
            "web.create", "web.set_html", "web.set_css", "web.set_javascript",
            "web.show", "web.close", "web.next_event",
            "gui.create_window", "gui.add_label", "gui.add_button", "gui.add_text_input",
            "gui.add_webview", "gui.set_text", "gui.set_enabled", "gui.show",
            "gui.close", "gui.next_event", "gui.wait_event"
        )

        fun requiredCapabilities(operation: String): Set<String>? = when (operation) {
            "web.create", "web.set_css", "web.show", "web.close", "web.next_event" -> setOf("web.content")
            "web.set_html" -> setOf("web.content", "web.script")
            "web.set_javascript" -> setOf("web.script")
            "gui.create_window", "gui.add_label", "gui.add_button", "gui.add_text_input",
            "gui.set_text", "gui.set_enabled", "gui.show", "gui.close",
            "gui.next_event", "gui.wait_event" -> setOf("gui.window")
            "gui.add_webview" -> setOf("gui.window", "web.content")
            else -> null
        }
    }
}

private class SimpleTextWatcher(private val onChanged: (String) -> Unit) : android.text.TextWatcher {
    override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
    override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
        onChanged(s?.toString().orEmpty())
    }
    override fun afterTextChanged(s: android.text.Editable?) = Unit
}
