package dev.risecircle.shell.feature.goals

import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class GoalsRepository @Inject constructor(
    private val api: GoalsApi,
    private val sessions: SessionManager
) {
    suspend fun listGoals(): Outcome<GoalListResponseDto> =
        sessions.withAuthenticatedCall { token -> api.listGoals("Bearer $token") }

    suspend fun createGoal(title: String, target: Int, unit: String): Outcome<GoalViewDto> =
        sessions.withAuthenticatedCall { token ->
            api.createGoal("Bearer $token", GoalCreateRequestDto(title = title, target = target, unit = unit))
        }

    suspend fun updateGoal(
        goalId: String,
        title: String?,
        target: Int?,
        version: Long
    ): Outcome<GoalViewDto> = sessions.withAuthenticatedCall { token ->
        api.updateGoal("Bearer $token", goalId, GoalUpdateRequestDto(title = title, target = target, version = version))
    }

    suspend fun deleteGoal(goalId: String): Outcome<Unit> =
        sessions.withAuthenticatedCall { token -> api.deleteGoal("Bearer $token", goalId) }
}
