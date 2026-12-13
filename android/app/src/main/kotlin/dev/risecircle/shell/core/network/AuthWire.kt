package dev.risecircle.shell.core.network

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class RegisterRequest(
    val email: String,
    val password: String,
    @SerialName("display_name") val displayName: String,
    val zone: String,
    @SerialName("terms_version") val termsVersion: String,
    @SerialName("adult_confirmed") val adultConfirmed: Boolean
)

@Serializable
data class OtpSendRequest(
    val email: String,
    val purpose: String = "verify_email"
)

@Serializable
data class VerifyOtpRequest(
    val email: String,
    val code: String
)

@Serializable
data class AcceptedResponse(
    val status: String
)

@Serializable
data class LoginRequest(
    val email: String,
    val password: String,
    @SerialName("device_id") val deviceId: String? = null
)

@Serializable
data class RefreshRequest(
    @SerialName("refresh_token") val refreshToken: String
)

@Serializable
data class SessionTokensResponse(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("expires_in") val expiresIn: Int,
    @SerialName("session_id") val sessionId: String
)

@Serializable
data class MeProfileResponse(
    val id: String,
    val email: String,
    @SerialName("display_name") val displayName: String,
    val zone: String,
    val state: String,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class PasswordResetRequest(
    val email: String
)

@Serializable
data class PasswordResetVerifyRequest(
    val email: String,
    val code: String
)

@Serializable
data class ResetGrantResponse(
    @SerialName("reset_grant") val resetGrant: String,
    @SerialName("expires_in") val expiresIn: Int
)

@Serializable
data class PasswordResetConfirmRequest(
    @SerialName("reset_grant") val resetGrant: String,
    @SerialName("new_password") val newPassword: String
)
