package dev.thangix.android

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HostContractTest {
    @Test
    fun onlyDocumentedOperationsAreAccepted() {
        assertTrue(ThangixAndroidHost.OPERATIONS.contains("gui.add_webview"))
        assertTrue(ThangixAndroidHost.OPERATIONS.contains("web.set_html"))
        assertTrue(!ThangixAndroidHost.OPERATIONS.contains("system.exec"))
        assertNull(ThangixAndroidHost.requiredCapabilities("system.exec"))
    }

    @Test
    fun webHtmlRequiresContentAndScriptCapabilities() {
        assertEquals(
            setOf("web.content", "web.script"),
            ThangixAndroidHost.requiredCapabilities("web.set_html")
        )
    }

    @Test
    fun embeddedWebViewRequiresGuiAndWebCapabilities() {
        assertEquals(
            setOf("gui.window", "web.content"),
            ThangixAndroidHost.requiredCapabilities("gui.add_webview")
        )
    }

    @Test
    fun javascriptHasItsOwnCapability() {
        assertEquals(
            setOf("web.script"),
            ThangixAndroidHost.requiredCapabilities("web.set_javascript")
        )
    }

    @Test
    fun allOperationsHaveCapabilityRequirements() {
        ThangixAndroidHost.OPERATIONS.forEach { operation ->
            assertTrue("Missing capability mapping for " + operation,
                ThangixAndroidHost.requiredCapabilities(operation)!!.isNotEmpty())
        }
    }
}
