package dev.risecircle.shell.core.realtime

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.network.TestTransportTrust
import dev.risecircle.shell.core.network.originRetrofit
import javax.inject.Singleton
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import retrofit2.Response
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.Query

@Serializable
data class StreamChangeViewDto(
    val seq: Long,
    @SerialName("event_id") val eventId: String,
    val kind: String,
    @SerialName("resource_id") val resourceId: String,
    val payload: JsonObject,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class SyncResponseDto(
    val stream: String,
    @SerialName("head_seq") val headSeq: Long,
    @SerialName("snapshot_required") val snapshotRequired: Boolean,
    val changes: List<StreamChangeViewDto>,
    @SerialName("next_cursor") val nextCursor: Long
)

@Serializable
data class WsHintEvent(
    val stream: String,
    val seq: Long,
    @SerialName("event_id") val eventId: String,
    val kind: String
)

interface SyncApi {
    @GET("/v1/sync")
    suspend fun sync(
        @Header("Authorization") authorization: String,
        @Query("stream") stream: String,
        @Query("cursor") cursor: Long,
        @Query("limit") limit: Int = 50
    ): Response<SyncResponseDto>
}

internal fun createSyncApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): SyncApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(SyncApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object RealtimeModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun provideSyncApi(): SyncApi = createSyncApi(defaultOrigin, allowTestLoopback = true)
}
