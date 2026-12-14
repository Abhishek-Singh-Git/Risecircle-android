package dev.risecircle.shell.core.push

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.network.TestTransportTrust
import dev.risecircle.shell.core.network.originRetrofit
import javax.inject.Singleton
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

@Serializable
data class DeviceBindRequest(
    val token: String,
    val platform: String = "android"
)

@Serializable
data class DeviceBindingResponse(
    @SerialName("installation_id") val installationId: String,
    val platform: String,
    @SerialName("binding_generation") val bindingGeneration: Int,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class NotificationPrefItem(
    val category: String,
    @SerialName("push_enabled") val pushEnabled: Boolean,
    @SerialName("quiet_hours_enabled") val quietHoursEnabled: Boolean
)

@Serializable
data class PreferencesResponse(
    val items: List<NotificationPrefItem>,
    @SerialName("server_time") val serverTime: String
)

@Serializable
data class InboxItem(
    val id: String,
    val category: String,
    @SerialName("target_kind") val targetKind: String,
    @SerialName("target_id") val targetId: String,
    val summary: String,
    @SerialName("created_at") val createdAt: String,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("read_at") val readAt: String? = null
)

@Serializable
data class InboxResponse(
    val items: List<InboxItem>,
    @SerialName("next_cursor") val nextCursor: String? = null,
    @SerialName("server_time") val serverTime: String
)

/** Authenticated /v1 device binding, notification preferences, and inbox endpoints. */
interface PushApi {
    @PUT("/v1/me/devices/{installation}")
    suspend fun bindDevice(
        @Header("Authorization") authorization: String,
        @Path("installation") installation: String,
        @Body body: DeviceBindRequest
    ): Response<DeviceBindingResponse>

    @DELETE("/v1/me/devices/{installation}")
    suspend fun unbindDevice(
        @Header("Authorization") authorization: String,
        @Path("installation") installation: String
    ): Response<Unit>

    @GET("/v1/me/notification-preferences")
    suspend fun getPreferences(
        @Header("Authorization") authorization: String
    ): Response<PreferencesResponse>

    @GET("/v1/inbox")
    suspend fun listInbox(
        @Header("Authorization") authorization: String,
        @Query("limit") limit: Int = 20
    ): Response<InboxResponse>
}

internal fun createPushApi(
    origin: HttpUrl,
    allowTestLoopback: Boolean = false,
    testTrust: TestTransportTrust? = null
): PushApi {
    val loopback = origin.host == "127.0.0.1" || origin.host == "localhost"
    require(origin.isHttps || allowTestLoopback && loopback)
    if (testTrust != null) {
        require(allowTestLoopback && origin.isHttps && loopback)
    }
    return originRetrofit(origin, transfer = false, testTrust = testTrust, authHeader = null)
        .create(PushApi::class.java)
}

@Module
@InstallIn(SingletonComponent::class)
object PushModule {
    private val defaultOrigin = "https://127.0.0.1:8443".toHttpUrl()

    @Provides
    @Singleton
    fun providePushApi(): PushApi =
        createPushApi(defaultOrigin, allowTestLoopback = true)
}
