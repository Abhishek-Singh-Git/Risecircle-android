package dev.risecircle.shell.core.network

import dev.risecircle.shell.BuildConfig
import dev.risecircle.shell.core.concurrency.AppDispatchers
import java.io.IOException
import java.time.DateTimeException
import java.util.UUID
import java.util.concurrent.TimeUnit.SECONDS
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509TrustManager
import kotlin.random.Random
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonObject
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.RequestBody
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Streaming
import retrofit2.http.Url

sealed interface Outcome<out T> {
    data class Received<T>(val value: T) : Outcome<T>
    data class Denied(val status: Int, val problem: Problem) : Outcome<Nothing>
    data class Unavailable(val retryAfterSeconds: Long? = null) : Outcome<Nothing>
    data object Unknown : Outcome<Nothing>
}

internal interface WireApi {
    @GET suspend fun page(@Url url: HttpUrl): Response<ResourcePage>
    @POST suspend fun write(
        @Url url: HttpUrl, @Header("Idempotency-Key") key: String, @Body body: JsonObject
    ): Response<Resource>
}

internal interface TransferApi {
    @Streaming @GET suspend fun get(@Url url: HttpUrl): Response<ResponseBody>
    @PUT suspend fun put(@Url url: HttpUrl, @Body body: RequestBody): Response<Unit>
}

internal data class TestTransportTrust(
    val socketFactory: SSLSocketFactory,
    val trustManager: X509TrustManager
)

// Only the local debug API and its WebSocket use this per-session public certificate.
internal fun OkHttpClient.Builder.localApiTrust(origin: HttpUrl): OkHttpClient.Builder {
    if (!BuildConfig.DEBUG || BuildConfig.API_CERT.isEmpty() || !origin.isHttps ||
        origin.host != "127.0.0.1" || origin.port != 8443) return this
    val bytes = java.util.Base64.getDecoder().decode(BuildConfig.API_CERT)
    val cert = java.security.cert.CertificateFactory.getInstance("X.509")
        .generateCertificate(bytes.inputStream()) as java.security.cert.X509Certificate
    // A stale debug APK must still open after the disposable certificate expires.
    if (runCatching { cert.checkValidity() }.isFailure) return this
    val store = java.security.KeyStore.getInstance(java.security.KeyStore.getDefaultType()).apply {
        load(null, null)
        setCertificateEntry("rise-debug-api", cert)
    }
    val factory = javax.net.ssl.TrustManagerFactory.getInstance(
        javax.net.ssl.TrustManagerFactory.getDefaultAlgorithm()
    )
    factory.init(store)
    val trust = factory.trustManagers.filterIsInstance<X509TrustManager>().single()
    val tls = javax.net.ssl.SSLContext.getInstance("TLS")
    tls.init(null, arrayOf(trust), null)
    return sslSocketFactory(tls.socketFactory, trust)
}

private fun client(
    origin: HttpUrl,
    transfer: Boolean,
    testTrust: TestTransportTrust? = null,
    authHeader: (() -> String?)? = null
): OkHttpClient =
    OkHttpClient.Builder()
        .connectTimeout(5, SECONDS)
        .readTimeout(if (transfer) 90 else 15, SECONDS)
        .writeTimeout(if (transfer) 90 else 15, SECONDS)
        .callTimeout(if (transfer) 90 else 25, SECONDS)
        .retryOnConnectionFailure(false)
        .followRedirects(false)
        .followSslRedirects(false)
        .apply {
            if (!transfer && testTrust != null) {
                sslSocketFactory(testTrust.socketFactory, testTrust.trustManager)
            } else if (!transfer) {
                localApiTrust(origin)
            }
        }
        .addNetworkInterceptor { chain ->
            val original = chain.request()
            val token = if (!transfer) authHeader?.invoke() else null
            val request = if (token != null && original.header("Authorization") == null) {
                original.newBuilder().header("Authorization", token).build()
            } else {
                original
            }
            val url = request.url
            if (url.scheme != origin.scheme || url.host != origin.host || url.port != origin.port ||
                url.username.isNotEmpty() || url.password.isNotEmpty() ||
                (transfer && request.header("Authorization") != null)
            ) throw IOException("Origin denied")
            // OkHttp may follow 503 with Retry-After: 0 even with connection retries off.
            val result = chain.proceed(request)
            if (result.code == 503 && result.header("Retry-After")?.toLongOrNull() == 0L) {
                result.newBuilder().header("Retry-After", "1").build()
            } else result
        }.build()

internal val appOrigin = BuildConfig.API_ORIGIN.toHttpUrl()

// Only the app modules' default origin is configurable. Keep transfers and explicit test origins isolated.
internal fun appEndpoint(origin: HttpUrl, transfer: Boolean): HttpUrl =
    if (!transfer && origin == "https://127.0.0.1:8443".toHttpUrl()) appOrigin else origin

internal fun originRetrofit(
    origin: HttpUrl,
    transfer: Boolean,
    testTrust: TestTransportTrust? = null,
    authHeader: (() -> String?)? = null
): Retrofit {
    val endpoint = if (testTrust == null) appEndpoint(origin, transfer) else origin
    return Retrofit.Builder()
        .baseUrl(endpoint.newBuilder().encodedPath("/").query(null).fragment(null).build())
        .client(client(endpoint, transfer, testTrust, authHeader))
        .addConverterFactory(wire.asConverterFactory("application/json".toMediaType()))
        .build()
}

private class AuthorityLost : Exception()

internal enum class Replay { Read, Protected, Once }

internal class RetryPolicy(
    private val pause: suspend (Long) -> Unit = { delay(it) },
    private val jitter: (Long) -> Long = { Random.nextLong(500, it + 1) }
) {
    suspend fun <T : Any> execute(mode: Replay, send: suspend () -> Response<T>): Outcome<T> {
        val uncertain = if (mode == Replay.Read) Outcome.Unavailable() else Outcome.Unknown
        return withTimeoutOrNull(25_000) {
            repeat(if (mode == Replay.Once) 1 else 3) { attempt ->
                currentCoroutineContext().ensureActive()
                val response = try {
                    send()
                } catch (_: AuthorityLost) {
                    return@withTimeoutOrNull Outcome.Denied(401, Problem.UNAUTHORIZED)
                } catch (_: IOException) {
                    currentCoroutineContext().ensureActive()
                    null
                } catch (_: IllegalArgumentException) {
                    return@withTimeoutOrNull uncertain
                } catch (_: DateTimeException) {
                    return@withTimeoutOrNull uncertain
                }
                if (response != null && response.isSuccessful) {
                    return@withTimeoutOrNull response.body()?.let { Outcome.Received(it) } ?: uncertain
                }
                val code = response?.code()
                if (response != null && code !in setOf(408,429,502,503,504)) {
                    val problem = response.errorBody()?.use {
                        try { wire.decodeFromString<Envelope>(it.string()).error.problem }
                        catch (_: IllegalArgumentException) { Problem.UNAVAILABLE }
                        catch (_: IOException) { Problem.UNAVAILABLE }
                    } ?: Problem.UNAVAILABLE
                    return@withTimeoutOrNull if (response.code() in 400..499)
                        Outcome.Denied(response.code(), problem) else uncertain
                }
                response?.errorBody()?.close()
                val raw = response?.headers()?.get("Retry-After")
                val wait = raw?.toLongOrNull()?.takeIf { it >= 0 }
                if (mode == Replay.Once || attempt == 2 || (raw != null && wait == null) ||
                    (wait ?: 0) >= 25
                ) return@withTimeoutOrNull if (mode == Replay.Read || code == 429)
                    Outcome.Unavailable(wait) else uncertain
                pause(maxOf(jitter(minOf(8000L, 1000L shl attempt)), (wait ?: 0) * 1000))
            }
            uncertain
        } ?: uncertain
    }
}

/** Only ordinary domain resources. No credential, transfer or arbitrary absolute URL here. */
class ResourceRepository internal constructor(
    private val origin: HttpUrl,
    private val threads: AppDispatchers,
    private val policy: RetryPolicy = RetryPolicy(),
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null,
    authHeader: (() -> String?)? = null
) {
    init {
        val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
        require(origin.isHttps || allowTestLoopback && loopback)
        if (testTrust != null) {
            require(allowTestLoopback && origin.isHttps && loopback)
        }
        require(origin.username.isEmpty() && origin.password.isEmpty() && origin.query == null)
    }

    private val effectiveOrigin = if (testTrust == null) appEndpoint(origin, false) else origin
    private val api by lazy { originRetrofit(origin, false, testTrust, authHeader).create(WireApi::class.java) }

    private fun endpoint(path: String): HttpUrl {
        require(path.matches(Regex("[a-zA-Z0-9_-]+(/[a-zA-Z0-9_-]+)*")))
        require(path.substringBefore('/') != "auth")
        return effectiveOrigin.newBuilder().encodedPath("/v1/$path").build()
    }

    suspend fun page(path: String, cursor: String? = null): Outcome<ResourcePage> =
        withContext(threads.io) {
            val url = endpoint(path).newBuilder().apply {
                if (cursor != null) addQueryParameter("cursor", cursor)
            }.build()
            policy.execute(Replay.Read) { api.page(url) }
        }

    suspend fun write(path: String, operation: UUID, body: JsonObject, replayProtected: Boolean = false,
                      authorize: suspend () -> Boolean): Outcome<Resource> =
        withContext(threads.io) {
            val url = endpoint(path)
            policy.execute(if (replayProtected) Replay.Protected else Replay.Once) {
                if (authorize()) api.write(url, operation.toString(), body)
                else throw AuthorityLost()
            }
        }
}

internal class Transfers(private val hosts: Set<String>, private val threads: AppDispatchers) {
    private fun api(url: HttpUrl): TransferApi {
        require(url.isHttps && url.host in hosts && url.port == 443 &&
            url.username.isEmpty() && url.password.isEmpty())
        return originRetrofit(url, true).create(TransferApi::class.java)
    }

    suspend fun upload(url: HttpUrl, body: RequestBody): Boolean = withContext(threads.io) {
        val response = api(url).put(url, body)
        response.errorBody()?.close()
        response.isSuccessful
    }

    suspend fun read(url: HttpUrl, consume: suspend (ResponseBody) -> Unit) = withContext(threads.io) {
        val reply = api(url).get(url)
        reply.errorBody()?.close()
        val stream = reply.body() ?: throw IOException("Transfer unavailable")
        stream.use { consume(it) }
    }
}
