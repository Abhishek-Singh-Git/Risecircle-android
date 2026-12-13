@file:Suppress("DEPRECATION")

package dev.risecircle.shell

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.*
import java.io.File
import java.security.KeyStore
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import kotlinx.coroutines.*
import kotlinx.serialization.json.*
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.Assert.*
import org.junit.Test

class TransportTest {
    private val threads = object : AppDispatchers {
        override val io = Dispatchers.IO
        override val main = Dispatchers.Default
        override val default = Dispatchers.Default
    }
    private fun fixture(name: String) = File(System.getProperty("rise.contracts"), "$name.json").readText()
    private val resource = """{"id":"4c582031-672e-42fc-bf87-ec51f9bf2b0a","version":1}"""
    private fun repo(server: MockWebServer, pause: suspend (Long) -> Unit = {}) =
        ResourceRepository(server.url("/"), threads, RetryPolicy(pause) { 500 }, true)

    @Test fun goldenWireContracts() {
        val page = wire.parseToJsonElement(fixture("page"))
        val parsed = wire.decodeFromJsonElement<ResourcePage>(page)
        assertNull(parsed.nextCursor)
        assertEquals(page, wire.encodeToJsonElement(parsed))
        val scalars = wire.parseToJsonElement(fixture("scalars"))
        val values = wire.decodeFromJsonElement<Scalars>(scalars)
        assertEquals("2026-12-13", values.localDate.toString())
        assertEquals(scalars, wire.encodeToJsonElement(values))
        for (error in wire.parseToJsonElement(fixture("errors")).jsonObject.values) {
            assertEquals(error, wire.encodeToJsonElement(wire.decodeFromJsonElement<Envelope>(error)))
        }
        val future = wire.decodeFromString<ResourcePage>(
            fixture("page").replace("null", "\"opaque_42\"").replaceFirst("{", "{\"extra\":0,")
        )
        assertEquals("opaque_42", future.nextCursor)
        assertEquals(Problem.UNAVAILABLE, ApiError("future", "", UUID.randomUUID().toString(), listOf()).problem)
    }

    @Test fun retryAfterAndBoundedReplay() = runBlocking {
        MockWebServer().use { server ->
            val waits = mutableListOf<Long>()
            val api = repo(server) { waits.add(it) }
            server.enqueue(MockResponse().setResponseCode(429).setHeader("Retry-After", "2"))
            server.enqueue(MockResponse().setResponseCode(503))
            server.enqueue(MockResponse().setBody(resource))
            val key = UUID.randomUUID()
            assertTrue(api.write("probe", key, JsonObject(emptyMap()), true) { true } is Outcome.Received)
            assertEquals(listOf(2000L, 500L), waits)
            repeat(3) { assertEquals(key.toString(), server.takeRequest(15, TimeUnit.SECONDS)!!.getHeader("Idempotency-Key")) }
            repeat(3) { server.enqueue(MockResponse().setResponseCode(408)) }
            assertTrue(api.page("probe") is Outcome.Unavailable)
            assertEquals(6, server.requestCount)
        }
    }

    @Test fun unsafeDropAndUnauthorizedAreNeverReplayed() = runBlocking {
        MockWebServer().use { server ->
            val api = repo(server)
            server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            server.enqueue(MockResponse().setResponseCode(401))
            val outcome = api.write("probe", UUID.randomUUID(), JsonObject(emptyMap())) { true }
            assertEquals(Outcome.Unknown, outcome)
            assertEquals(1, server.requestCount)
            assertEquals(401, (api.page("probe") as Outcome.Denied).status)
            assertEquals(2, server.requestCount)
        }
    }

    @Test fun malformedAndRedirectFailClosed() = runBlocking {
        MockWebServer().use { server ->
            val api = repo(server)
            server.enqueue(MockResponse().setBody("{"))
            server.enqueue(MockResponse().setResponseCode(307).addHeader("Location", "/other"))
            assertTrue(api.page("probe") is Outcome.Unavailable)
            assertTrue(api.page("probe") is Outcome.Unavailable)
            assertEquals(2, server.requestCount)
            assertTrue(runCatching { ResourceRepository(server.url("/"), threads) }.isFailure)
            assertTrue(runCatching { api.page("../auth") }.isFailure)
            val transfer = Transfers(setOf("approved.invalid"), threads)
            assertTrue(runCatching { transfer.read("https://other.invalid/x".toHttpUrl()) {} }
                .exceptionOrNull() is IllegalArgumentException)
        }
    }

    @Test fun longRetryAfterAndRevocationStopSending() = runBlocking {
        MockWebServer().use { server ->
            val api = repo(server) { fail("Unexpected retry") }
            server.enqueue(MockResponse().setResponseCode(429).setHeader("Retry-After", "60"))
            assertEquals(Outcome.Unavailable(60), api.page("probe"))
            assertEquals(Outcome.Denied(401, Problem.UNAUTHORIZED),
                api.write("probe", UUID.randomUUID(), JsonObject(emptyMap()), true) { false })
            assertEquals(1, server.requestCount)
            assertTrue(runCatching { api.page("auth/login") }.isFailure)
        }
    }

    @Test fun offlineReadsBoundAttemptsAndUnsafe503SendsOnce() = runBlocking {
        var attempts = 0
        val result = RetryPolicy(pause = {}).execute<Resource>(Replay.Read) {
            attempts++
            throw java.net.UnknownHostException()
        }
        assertEquals(Outcome.Unavailable(), result)
        assertEquals(3, attempts)
        MockWebServer().use { server ->
            val api = repo(server)
            server.enqueue(MockResponse().setResponseCode(503).addHeader("Retry-After", "0"))
            server.enqueue(MockResponse().setBody(resource))
            assertEquals(Outcome.Unknown,
                api.write("probe", UUID.randomUUID(), JsonObject(emptyMap())) { true })
            assertEquals(1, server.requestCount)
        }
    }

    @Test fun cancelledCallStops() = runBlocking {
        MockWebServer().use { server ->
            val api = repo(server)
            server.enqueue(MockResponse().setHeadersDelay(2, TimeUnit.SECONDS).setBody(fixture("page")))
            val task = async(Dispatchers.IO) { api.page("probe") }
            assertNotNull(server.takeRequest(15, TimeUnit.SECONDS))
            withTimeout(1000) { task.cancelAndJoin() }
            assertTrue(task.isCancelled)
            assertEquals(1, server.requestCount)
        }
    }

    @Test fun safeReadRecoversAfterDisconnect() = runBlocking {
        MockWebServer().use { server ->
            val api = repo(server)
            server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            server.enqueue(MockResponse().setBody(fixture("page")))
            assertTrue(api.page("probe") is Outcome.Received)
            assertEquals(2, server.requestCount)
        }
    }

    @Test fun rejectsInsecureProductionConfigAndNonLoopbackTrust() {
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(null as KeyStore?)
        val manager = factory.trustManagers.filterIsInstance<X509TrustManager>().first()
        val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(manager), null) }
        val trust = TestTransportTrust(ssl.socketFactory, manager)
        assertTrue(runCatching { ResourceRepository("http://api.example.com/".toHttpUrl(), threads) }.isFailure)
        assertTrue(runCatching { ResourceRepository("http://127.0.0.1:8080/".toHttpUrl(), threads) }.isFailure)
        assertTrue(runCatching {
            ResourceRepository("https://api.example.com/".toHttpUrl(), threads, testTrust = trust)
        }.isFailure)
        assertTrue(runCatching {
            ResourceRepository("https://api.example.com/".toHttpUrl(), threads, allowTestLoopback = true, testTrust = trust)
        }.isFailure)
        assertTrue(runCatching {
            ResourceRepository("http://127.0.0.1:8080/".toHttpUrl(), threads, allowTestLoopback = true, testTrust = trust)
        }.isFailure)
        assertTrue(runCatching {
            ResourceRepository("https://user:pass@127.0.0.1:8080/".toHttpUrl(), threads, allowTestLoopback = true)
        }.isFailure)
        assertTrue(runCatching {
            runBlocking { Transfers(setOf("approved.invalid"), threads).read("http://approved.invalid/x".toHttpUrl()) {} }
        }.isFailure)
    }

    @Test fun decodesOldSupportedAndAdditiveFixtures() = runBlocking {
        val oldErrors = """{"429":{"error":{"code":"rate_limited","message":"Too many requests.","request_id":"4c582031-672e-42fc-bf87-ec51f9bf2b0a","fields":[]}}}"""
        val decodedOld = wire.parseToJsonElement(oldErrors).jsonObject["429"]!!
        val envelope = wire.decodeFromJsonElement<Envelope>(decodedOld)
        assertEquals(Problem.RATE_LIMITED, envelope.error.problem)
        assertTrue(envelope.error.fields.isEmpty())
        MockWebServer().use { server ->
            val api = ResourceRepository(server.url("/"), threads, RetryPolicy({}) { 500 }, true) {
                "Bearer fixture-token"
            }
            server.enqueue(MockResponse().setBody(fixture("page")))
            assertTrue(api.page("probe") is Outcome.Received)
            assertEquals("Bearer fixture-token", server.takeRequest(5, TimeUnit.SECONDS)!!.getHeader("Authorization"))
        }
    }
}
