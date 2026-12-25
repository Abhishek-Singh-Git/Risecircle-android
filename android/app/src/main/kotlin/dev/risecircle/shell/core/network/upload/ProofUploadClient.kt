package dev.risecircle.shell.core.network.upload

import dev.risecircle.shell.BuildConfig
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateFactory
import java.util.Base64
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

sealed interface UploadPutResult {
    data object Uploaded : UploadPutResult
    data class Rejected(val code: Int) : UploadPutResult
    data object DisallowedHost : UploadPutResult
    data object NetworkError : UploadPutResult
}

/**
 * Isolated upload client for pre-signed object storage PUTs.
 * Never attaches API Authorization headers, never caches, and never retries on 4xx/5xx.
 */
@Singleton
class ProofUploadClient @Inject constructor() {
    private val client = OkHttpClient.Builder()
        .cache(null)
        .retryOnConnectionFailure(false)
        .followRedirects(false)
        .followSslRedirects(false)
        .connectTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .callTimeout(90, TimeUnit.SECONDS)
        .addNetworkInterceptor { chain ->
            val response = chain.proceed(chain.request())
            // OkHttp can replay a PUT on a 503 with Retry-After: 0.
            if (response.code == 503) response.newBuilder().removeHeader("Retry-After").build()
            else response
        }
        .build()

    // Only this dedicated client trusts the explicitly supplied debug certificate.
    private val localClient by lazy {
        val cert = CertificateFactory.getInstance("X.509").generateCertificate(
            Base64.getDecoder().decode(BuildConfig.PROOF_CERT).inputStream()
        )
        val store = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null, null)
            setCertificateEntry("local-proof", cert)
        }
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(store)
        val trust = factory.trustManagers.filterIsInstance<X509TrustManager>().single()
        val context = SSLContext.getInstance("TLS")
        context.init(null, arrayOf(trust), null)
        client.newBuilder().sslSocketFactory(context.socketFactory, trust).build()
    }

    internal fun isAllowedProviderUrl(url: HttpUrl, localEnabled: Boolean): Boolean {
        if (!url.isHttps || url.username.isNotEmpty() || url.password.isNotEmpty() ||
            url.fragment != null
        ) return false
        if (url.host == "storage.local") return url.port == 443
        if (url.port == 443 && matchesAllowedHost(url.host, BuildConfig.PROOF_UPLOAD_HOSTS)) {
            return true
        }
        return localEnabled && url.host == "127.0.0.1" && url.port == 9443 &&
            url.query == null && url.encodedPath.matches(Regex("/put/[A-Za-z0-9_-]{43}"))
    }

    private fun matchesAllowedHost(host: String, rawAllowlist: String): Boolean {
        val h = host.lowercase()
        if (h == "localhost" || h == "127.0.0.1" || rawAllowlist.isBlank()) return false
        return rawAllowlist.split(',').map { it.trim().lowercase() }.filter { it.isNotEmpty() }.any { pattern ->
            if (pattern.startsWith("*.")) {
                val suffix = pattern.removePrefix("*")
                h.endsWith(suffix) && h.length > suffix.length
            } else {
                h == pattern
            }
        }
    }

    fun putConditional(
        signedUrl: String,
        requiredHeaders: Map<String, String>,
        bytes: ByteArray
    ): UploadPutResult {
        val parsed = signedUrl.toHttpUrlOrNull() ?: return UploadPutResult.DisallowedHost
        val localEnabled = BuildConfig.DEBUG && BuildConfig.PROOF_CERT.isNotEmpty()
        if (!isAllowedProviderUrl(parsed, localEnabled)) return UploadPutResult.DisallowedHost

        val mime = requiredHeaders["Content-Type"]
        val checksum = requiredHeaders["x-amz-checksum-sha256"]
        if (requiredHeaders.size != 4 || requiredHeaders["If-None-Match"] != "*" ||
            requiredHeaders["Content-Length"] != bytes.size.toString() ||
            mime == null || mime !in setOf("image/jpeg", "image/png", "video/mp4") ||
            checksum == null || checksum != Base64.getEncoder().encodeToString(
                MessageDigest.getInstance("SHA-256").digest(bytes)
            )
        ) return UploadPutResult.Rejected(400)

        val request = Request.Builder()
            .url(parsed)
            .put(bytes.toRequestBody(mime.toMediaType()))
            .header("If-None-Match", "*")
            .header("x-amz-checksum-sha256", checksum)
            .build()
        return try {
            val transport = if (parsed.host == "127.0.0.1") localClient else client
            transport.newCall(request).execute().use { resp ->
                if (resp.isSuccessful) UploadPutResult.Uploaded else UploadPutResult.Rejected(resp.code)
            }
        } catch (_: IOException) {
            UploadPutResult.NetworkError
        } catch (_: GeneralSecurityException) {
            UploadPutResult.NetworkError
        } catch (_: IllegalArgumentException) {
            UploadPutResult.NetworkError
        }
    }
}
