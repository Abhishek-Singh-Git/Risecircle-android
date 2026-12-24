package dev.risecircle.shell.core.network.upload

import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ProofUploadClientTest {
    private val client = ProofUploadClient()
    private val path = "/put/" + "a".repeat(43)

    @Test
    fun onlyExplicitDebugProviderAcceptsLoopback() {
        val url = "https://127.0.0.1:9443$path".toHttpUrl()
        assertTrue(client.isAllowedProviderUrl(url, true))
        assertFalse(client.isAllowedProviderUrl(url, false))
        assertTrue(client.isAllowedProviderUrl("https://storage.local/key".toHttpUrl(), false))
        listOf(
            "http://127.0.0.1:9443$path", "https://127.0.0.1:8443$path",
            "https://localhost:9443$path", "https://127.0.0.1:9443/v1/uploads",
            "$url?x", "$url#x", "https://user@127.0.0.1:9443$path",
            "https://storage.local:444/key", "https://storage.local.example/key"
        ).forEach { assertFalse(it, client.isAllowedProviderUrl(it.toHttpUrl(), true)) }
    }

    @Test
    fun rejectsExtraHeadersAndWrongPayloadBeforeNetwork() {
        val headers = mapOf(
            "Content-Type" to "image/jpeg", "Content-Length" to "1",
            "If-None-Match" to "*", "x-amz-checksum-sha256" to
                "S/USLzRFVMU73i67jNK349FgCtYxw4Wl18ziPHeFRZo="
        )
        for (extra in listOf("Host", "Authorization", "Cookie", "Content-Encoding")) {
            assertEquals(UploadPutResult.Rejected(400), client.putConditional(
                "https://storage.local/key", headers + (extra to "invalid"), byteArrayOf(1)
            ))
        }
        assertEquals(UploadPutResult.Rejected(400), client.putConditional(
            "https://storage.local/key", headers, byteArrayOf(2)
        ))
    }
}
