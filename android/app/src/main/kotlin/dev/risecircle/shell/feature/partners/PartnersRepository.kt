package dev.risecircle.shell.feature.partners

import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class PartnersRepository @Inject constructor(
    private val api: PartnersApi,
    private val sessions: SessionManager
) {
    suspend fun setAvailability(
        circleId: String,
        date: String,
        available: Boolean
    ): Outcome<AvailabilityResponseDto> = sessions.withAuthenticatedCall { bearer ->
        api.putAvailability(bearer, AvailabilityPutRequestDto(circleId, date, available))
    }

    suspend fun listAssignments(): Outcome<AssignmentListResponseDto> =
        sessions.withAuthenticatedCall { bearer -> api.listAssignments(bearer) }
}
