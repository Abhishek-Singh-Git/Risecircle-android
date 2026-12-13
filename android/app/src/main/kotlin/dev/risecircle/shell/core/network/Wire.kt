package dev.risecircle.shell.core.network

import java.time.Instant
import java.time.LocalDate
import java.util.UUID
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

internal val wire = Json { ignoreUnknownKeys = true }

private fun utc(value: String): Instant {
    require(value.endsWith("Z"))
    return Instant.parse(value)
}

private fun uuid(value: String): UUID = UUID.fromString(value).also {
    require(it.toString() == value)
}

@Serializable
data class Resource(val id: String, val version: Long) {
    init { uuid(id); require(version > 0) }
}

@Serializable
data class ResourcePage(
    val items: List<Resource>,
    @SerialName("next_cursor") val nextCursor: String?,
    @SerialName("server_time") val serverTime: String
) {
    init {
        require(items.size <= 50)
        require(nextCursor == null || nextCursor.matches(Regex("[A-Za-z0-9_-]{1,512}")))
        utc(serverTime)
    }
    val instant: Instant get() = utc(serverTime)
}

@Serializable
data class Scalars(
    val date: String,
    @SerialName("duration_ms") val durationMs: Long,
    val timestamp: String
) {
    init { LocalDate.parse(date); utc(timestamp); require(durationMs >= 0) }
    val localDate: LocalDate get() = LocalDate.parse(date)
}

enum class Problem {
    BAD_REQUEST, UNAUTHORIZED, FORBIDDEN, NOT_FOUND, METHOD_NOT_ALLOWED,
    CONFLICT, GONE, TOO_LARGE, UNSUPPORTED_MEDIA_TYPE, VALIDATION_ERROR,
    RATE_LIMITED, INTERNAL_ERROR, UNAVAILABLE
}

@Serializable
data class ApiError(
    val code: String,
    val message: String,
    @SerialName("request_id") val requestId: String,
    val fields: List<String>
) {
    init { uuid(requestId); require(fields.size <= 50) }
    val problem: Problem get() = Problem.entries.firstOrNull { it.name.lowercase() == code }
        ?: Problem.UNAVAILABLE
}

@Serializable
data class Envelope(val error: ApiError)
