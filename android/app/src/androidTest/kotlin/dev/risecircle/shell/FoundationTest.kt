package dev.risecircle.shell

import android.util.Base64
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dagger.hilt.android.EntryPointAccessors
import dev.risecircle.shell.core.network.*
import dev.risecircle.shell.core.storage.Generation
import dev.risecircle.shell.core.storage.Phase
import dev.risecircle.shell.core.sync.*
import java.io.ByteArrayInputStream
import java.security.KeyStore
import java.security.cert.CertificateFactory
import java.util.UUID
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.*
import org.junit.Assume
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FoundationTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val entry = EntryPointAccessors.fromApplication(context, StorageEntry::class.java)

    private fun args() = InstrumentationRegistry.getArguments()

    private fun required(key: String): String =
        checkNotNull(args().getString(key)) { "Missing instrumentation arg: $key" }

    private fun assumeLiveBackendConfigured() {
        val liveKeys = listOf(
            "riseAsgiOnePort",
            "riseAsgiTwoPort",
            "riseCertB64",
            "riseTokenA",
            "riseTokenB",
            "riseOpDrop",
            "riseOpQueue",
            "riseOpRollback",
            "riseOpSafety"
        )
        Assume.assumeTrue(
            "Skipping live FoundationTest: no backend instrumentation args supplied.",
            liveKeys.any { !args().getString(it).isNullOrBlank() }
        )
    }

    private fun isolatedTrust(certB64: String): TestTransportTrust {
        val der = Base64.decode(certB64, Base64.DEFAULT)
        val cert = CertificateFactory.getInstance("X.509")
            .generateCertificate(ByteArrayInputStream(der))
        val keyStore = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null, null)
            setCertificateEntry("rise-foundation-test", cert)
        }
        val tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply {
            init(keyStore)
        }
        val manager = tmf.trustManagers.filterIsInstance<X509TrustManager>().first()
        val ssl = SSLContext.getInstance("TLS").apply { init(null, arrayOf(manager), null) }
        return TestTransportTrust(ssl.socketFactory, manager)
    }

    private fun repo(
        port: String,
        trust: TestTransportTrust?,
        token: String? = null
    ): ResourceRepository = ResourceRepository(
        "https://localhost:$port/".toHttpUrl(),
        entry.dispatchers(),
        allowTestLoopback = true,
        testTrust = trust,
        authHeader = token?.let { value -> { "Bearer $value" } }
    )

    private fun payload(label: String): JsonObject =
        JsonObject(mapOf("item" to JsonPrimitive(label)))

    @Test
    fun emulatorToAsgiPostgresAndWorkerPath() {
        assumeLiveBackendConfigured()
        runBlocking(Dispatchers.IO) {
            val port1 = required("riseAsgiOnePort")
            val port2 = required("riseAsgiTwoPort")
            val trust = isolatedTrust(required("riseCertB64"))
            val tokenA = required("riseTokenA")
            val tokenB = required("riseTokenB")
            val opDrop = UUID.fromString(required("riseOpDrop"))
            val opQueue = UUID.fromString(required("riseOpQueue"))
            val opRollback = UUID.fromString(required("riseOpRollback"))

            // Reject insecure production configs and untrusted self-signed TLS without test trust.
            assertTrue(runCatching {
                ResourceRepository("http://localhost:$port1/".toHttpUrl(), entry.dispatchers())
            }.isFailure)
            assertTrue(runCatching {
                ResourceRepository("https://localhost:$port1/".toHttpUrl(), entry.dispatchers(), testTrust = trust)
            }.isFailure)
            val untrusted = ResourceRepository(
                "https://localhost:$port1/".toHttpUrl(),
                entry.dispatchers(),
                allowTestLoopback = true,
                authHeader = { "Bearer $tokenA" }
            )
            assertTrue(untrusted.page("foundation/items") is Outcome.Unavailable)

            val anon = repo(port1, trust, null)
            val forged = repo(port1, trust, "forged.invalid.token")
            val api1A = repo(port1, trust, tokenA)
            val api2A = repo(port2, trust, tokenA)
            val api2B = repo(port2, trust, tokenB)

            // Authentication boundary: anonymous and forged credentials fail closed with 401 Envelope.
            assertEquals(Outcome.Denied(401, Problem.UNAUTHORIZED), anon.page("foundation/items"))
            assertEquals(Outcome.Denied(401, Problem.UNAUTHORIZED), forged.page("foundation/items"))

            // Old supported fixture and golden scalars decode cleanly.
            val oldPage = api1A.page("foundation/old-page")
            assertTrue(oldPage is Outcome.Received)
            assertEquals(1, (oldPage as Outcome.Received).value.items.size)
            val scalars = wire.decodeFromString<Scalars>(
                """{"date":"2026-12-13","duration_ms":1250,"timestamp":"2026-12-13T00:00:00Z"}"""
            )
            assertEquals("2026-12-13", scalars.localDate.toString())

            // Drop response after commit on ASGI #1, then retry with the same Idempotency-Key on ASGI #2.
            val dropped = api1A.write("foundation/items", opDrop, payload("drop-after-commit"), false) { true }
            assertEquals(Outcome.Unknown, dropped)
            val replayed = api2A.write("foundation/items", opDrop, payload("drop-after-commit"), true) { true }
            assertTrue(replayed is Outcome.Received)
            val created = (replayed as Outcome.Received).value
            assertEquals(1L, created.version)

            // Reusing the same Idempotency-Key with a changed body must fail with 409 conflict.
            assertEquals(
                Outcome.Denied(409, Problem.CONFLICT),
                api2A.write("foundation/items", opDrop, payload("mutated"), false) { true }
            )

            // Tenant isolation: Actor B cannot read Actor A's resource or see it in listings.
            assertEquals(
                Outcome.Denied(404, Problem.NOT_FOUND),
                api2B.page("foundation/item", cursor = created.id)
            )
            val listB = api2B.page("foundation/items") as Outcome.Received
            assertTrue(listB.value.items.isEmpty())
            val listA = api2A.page("foundation/items") as Outcome.Received
            assertEquals(listOf(created.id), listA.value.items.map { it.id })

            // WorkManager + Room + Keystore queued intent reaches ASGI #2 -> PostgreSQL -> worker.
            val queue = entry.queue()
            val gen = Generation(UUID.randomUUID())
            val ref = IntentRef(opQueue, UUID.randomUUID())
            val source = object : AuthorizedSource {
                override suspend fun isCurrent(generation: Generation) = generation == gen
                override suspend fun resolve(generation: Generation, intent: IntentRef): Command? =
                    if (intent == ref) Command("foundation/items", payload("queued-work"), true) else null
            }
            try {
                queue.attach(gen, source, api2A)
                queue.enqueue(gen, ref)
                withTimeout(30_000) {
                    queue.state.first { it is SyncState.Changed && it.operation == opQueue && it.phase == Phase.confirmed }
                }
                assertEquals(Phase.confirmed, queue.phase(gen, opQueue))
            } finally {
                queue.detach()
            }

            // Rollback path fails cleanly with sanitized 500 -> Outcome.Unknown and persists nothing.
            val rolledBack = api2A.write("foundation/rollback", opRollback, payload("must-rollback"), false) { true }
            assertEquals(Outcome.Unknown, rolledBack)
        }
    }

    @Test
    fun foundationRedisOutage() {
        assumeLiveBackendConfigured()
        runBlocking(Dispatchers.IO) {
            val port2 = required("riseAsgiTwoPort")
            val trust = isolatedTrust(required("riseCertB64"))
            val tokenA = required("riseTokenA")
            val api2A = repo(port2, trust, tokenA)
            val phase = args().getString("risePhase")

            if (phase != "redisOutage") {
                // While Redis is running, verify ordinary admission and 429 Retry-After decoding.
                assertTrue(api2A.page("foundation/burst") is Outcome.Received)
                assertTrue(api2A.page("foundation/burst") is Outcome.Received)
                val limited = api2A.page("foundation/burst")
                assertTrue(limited is Outcome.Unavailable)
                val delay = (limited as Outcome.Unavailable).retryAfterSeconds
                assertNotNull(delay)
                assertTrue(delay!! in 25..45)
            } else {
                // While Redis is stopped, ordinary routes fail closed (503) and safety withdrawal succeeds.
                assertEquals(Outcome.Unavailable(), api2A.page("foundation/items"))
                val opSafety = UUID.fromString(required("riseOpSafety"))
                val safety = api2A.write("foundation/safety-revoke", opSafety, payload("revoke"), false) { true }
                assertTrue(safety is Outcome.Received)
            }
        }
    }
}
