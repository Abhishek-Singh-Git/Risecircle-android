package dev.risecircle.shell.core.network.upload

import java.io.IOException
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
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
    private val client: OkHttpClient = OkHttpClient.Builder()
        .cache(null)
        .retryOnConnectionFailure(false)
        .connectTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()

    fun isAllowedProviderUrl(
        url: HttpUrl,
        allowedHosts: Set<String>,
        allowLoopback: Boolean = true
    ): Boolean {
        val isLoopback = url.host == "127.0.0.1" || url.host == "localhost"
        if (!url.isHttps && !(allowLoopback && isLoopback)) return false
        return url.host in allowedHosts || (allowLoopback && isLoopback)
    }

    fun putConditional(
        signedUrl: String,
        requiredHeaders: Map<String, String>,
        bytes: ByteArray,
        allowedHosts: Set<String> = setOf("storage.local")
    ): UploadPutResult {
        val parsed = signedUrl.toHttpUrlOrNull() ?: return UploadPutResult.DisallowedHost
        if (!isAllowedProviderUrl(parsed, allowedHosts)) {
            return UploadPutResult.DisallowedHost
        }
        val contentType = (requiredHeaders["Content-Type"] ?: "application/octet-stream").toMediaType()
        val builder = Request.Builder()
            .url(parsed)
            .put(bytes.toRequestBody(contentType))

        for ((name, value) in requiredHeaders) {
            if (!name.equals("Authorization", ignoreCase = true) &&
                !name.equals("Content-Length", ignoreCase = true) &&
                !name.equals("Content-Type", ignoreCase = true)
            ) {
                builder.header(name, value)
            }
        }

        return try {
            client.newCall(builder.build()).execute().use { resp ->
                if (resp.isSuccessful) {
                    UploadPutResult.Uploaded
                } else {
                    UploadPutResult.Rejected(resp.code)
                }
            }
        } catch (_: IOException) {
            UploadPutResult.NetworkError
        }
    }
}
