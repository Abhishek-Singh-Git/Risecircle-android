package dev.risecircle.shell.feature.auth

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.time.ZoneId
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** In-memory only UI state for auth & recovery. Secrets never enter SavedStateHandle. */
data class AuthUiState(
    val email: String = "",
    val password: String = "",
    val displayName: String = "",
    val zone: String = ZoneId.systemDefault().id,
    val adultConfirmed: Boolean = false,
    val termsAccepted: Boolean = false,
    val otpCode: String = "",
    val newPassword: String = "",
    val busy: Boolean = false,
    val error: String? = null,
    val notice: String? = null
)

sealed interface AuthNavEvent {
    data object ToVerifyEmail : AuthNavEvent
    data object ToSignIn : AuthNavEvent
    data object ToRecoverVerify : AuthNavEvent
    data object ToRecoverConfirm : AuthNavEvent
    data object ToProfile : AuthNavEvent
}

@HiltViewModel
class AuthViewModel @Inject constructor(
    private val repository: AuthRepository,
    private val sessionManager: SessionManager
) : ViewModel() {
    val sessionState: StateFlow<SessionState> = sessionManager.state

    private val _ui = MutableStateFlow(AuthUiState())
    val ui: StateFlow<AuthUiState> = _ui.asStateFlow()

    private val _nav = MutableStateFlow<AuthNavEvent?>(null)
    val nav: StateFlow<AuthNavEvent?> = _nav.asStateFlow()

    // In-memory only; never stored in SavedStateHandle or navigation arguments.
    private var activeResetGrant: String? = null
    private var activeJob: Job? = null

    fun consumeNav() {
        _nav.value = null
    }

    fun updateEmail(value: String) = _ui.update { it.copy(email = value, error = null) }
    fun updatePassword(value: String) = _ui.update { it.copy(password = value, error = null) }
    fun updateDisplayName(value: String) = _ui.update { it.copy(displayName = value, error = null) }
    fun updateZone(value: String) = _ui.update { it.copy(zone = value, error = null) }
    fun updateAdultConfirmed(value: Boolean) = _ui.update { it.copy(adultConfirmed = value, error = null) }
    fun updateTermsAccepted(value: Boolean) = _ui.update { it.copy(termsAccepted = value, error = null) }
    fun updateOtpCode(value: String) = _ui.update {
        it.copy(otpCode = value.filter { digit -> digit in '0'..'9' }.take(6), error = null)
    }
    fun updateNewPassword(value: String) = _ui.update { it.copy(newPassword = value, error = null) }

    fun signIn() {
        val current = _ui.value
        if (current.busy) return
        if (current.email.isBlank() || current.password.isEmpty()) {
            _ui.update { it.copy(error = "Enter your email and password.") }
            return
        }
        launchWork {
            val result = repository.login(current.email, current.password)
            _ui.update { it.copy(password = "") }
            when (result) {
                is Outcome.Received -> _nav.value = AuthNavEvent.ToProfile
                is Outcome.Denied -> _ui.update {
                    it.copy(error = "Email or password did not match.")
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(error = rateMessage(result.retryAfterSeconds))
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(error = "Could not reach the server. Check your connection.")
                }
            }
        }
    }

    fun register() {
        val current = _ui.value
        if (current.busy) return
        if (current.displayName.trim().let { it.codePointCount(0, it.length) } !in 1..50 ||
            current.email.isBlank() || current.zone.isBlank() ||
            current.password.codePointCount(0, current.password.length) !in 15..128
        ) {
            _ui.update {
                it.copy(error = "Check your name (1–50 characters), email, time zone and password (15–128 characters).")
            }
            return
        }
        if (!current.adultConfirmed || !current.termsAccepted) {
            _ui.update { it.copy(error = "Confirm you are 18+ and accept the terms to continue.") }
            return
        }
        launchWork {
            val result = repository.register(
                email = current.email,
                password = current.password,
                displayName = current.displayName,
                zone = current.zone,
                termsVersion = "2026-12-01",
                adultConfirmed = true
            )
            _ui.update { it.copy(password = "") }
            when (result) {
                is Outcome.Received -> {
                    _ui.update { it.copy(otpCode = "", notice = "Check your email for a 6-digit code.") }
                    _nav.value = AuthNavEvent.ToVerifyEmail
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(error = "Please check your registration details and try again.")
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(error = rateMessage(result.retryAfterSeconds))
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(error = "Could not reach the server. Check your connection.")
                }
            }
        }
    }

    fun verifyEmail() {
        val current = _ui.value
        if (current.busy || current.otpCode.length != 6) {
            if (!current.busy) _ui.update { it.copy(error = "Enter the 6-digit code.") }
            return
        }
        launchWork {
            val result = repository.verifyEmail(current.email, current.otpCode)
            _ui.update { it.copy(otpCode = "") }
            when (result) {
                is Outcome.Received -> {
                    _ui.update { it.copy(notice = "Email verified. You can sign in now.") }
                    _nav.value = AuthNavEvent.ToSignIn
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(error = "That code did not match or has expired.")
                }
                is Outcome.Unavailable -> _ui.update {
                    it.copy(error = rateMessage(result.retryAfterSeconds))
                }
                Outcome.Unknown -> _ui.update {
                    it.copy(error = "Could not reach the server. Check your connection.")
                }
            }
        }
    }

    fun resendVerificationOtp() {
        val current = _ui.value
        if (current.busy) return
        launchWork {
            when (val result = repository.resendVerificationOtp(current.email)) {
                is Outcome.Received -> _ui.update {
                    it.copy(notice = "If eligible, a fresh verification code is on its way.")
                }
                is Outcome.Denied -> _ui.update { it.copy(error = "Could not send a code right now.") }
                is Outcome.Unavailable -> _ui.update { it.copy(error = rateMessage(result.retryAfterSeconds)) }
                Outcome.Unknown -> _ui.update { it.copy(error = "Connection unavailable.") }
            }
        }
    }

    fun requestPasswordReset() {
        val current = _ui.value
        if (current.busy || current.email.isBlank()) {
            if (!current.busy) _ui.update { it.copy(error = "Enter your email address.") }
            return
        }
        launchWork {
            when (val result = repository.requestPasswordReset(current.email)) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(otpCode = "", notice = "If an active account matches, a code was sent.")
                    }
                    _nav.value = AuthNavEvent.ToRecoverVerify
                }
                is Outcome.Denied -> _ui.update { it.copy(error = "Enter a valid email address.") }
                is Outcome.Unavailable -> _ui.update { it.copy(error = rateMessage(result.retryAfterSeconds)) }
                Outcome.Unknown -> _ui.update { it.copy(error = "Connection unavailable.") }
            }
        }
    }

    fun verifyPasswordReset() {
        val current = _ui.value
        if (current.busy || current.otpCode.length != 6) {
            if (!current.busy) _ui.update { it.copy(error = "Enter the 6-digit reset code.") }
            return
        }
        launchWork {
            val result = repository.verifyPasswordReset(current.email, current.otpCode)
            _ui.update { it.copy(otpCode = "") }
            when (result) {
                is Outcome.Received -> {
                    activeResetGrant = result.value.resetGrant
                    _ui.update { it.copy(newPassword = "", notice = "Choose a new password.") }
                    _nav.value = AuthNavEvent.ToRecoverConfirm
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(error = "That reset code did not match or has expired.")
                }
                is Outcome.Unavailable -> _ui.update { it.copy(error = rateMessage(result.retryAfterSeconds)) }
                Outcome.Unknown -> _ui.update { it.copy(error = "Connection unavailable.") }
            }
        }
    }

    fun confirmPasswordReset() {
        val current = _ui.value
        val grant = activeResetGrant
        if (current.busy) return
        if (grant == null) {
            _ui.update { it.copy(error = "Reset session expired. Request a new code.") }
            return
        }
        if (current.newPassword.codePointCount(0, current.newPassword.length) !in 15..128) {
            _ui.update { it.copy(error = "Use 15–128 characters for your new password.") }
            return
        }
        launchWork {
            val result = repository.confirmPasswordReset(grant, current.newPassword)
            activeResetGrant = null
            _ui.update { it.copy(newPassword = "") }
            when (result) {
                is Outcome.Received -> {
                    _ui.update {
                        it.copy(notice = "Password updated. Sign in with your new password.")
                    }
                    _nav.value = AuthNavEvent.ToSignIn
                }
                is Outcome.Denied -> _ui.update {
                    it.copy(error = "Reset grant expired or invalid. Request a new code.")
                }
                is Outcome.Unavailable -> _ui.update { it.copy(error = rateMessage(result.retryAfterSeconds)) }
                Outcome.Unknown -> _ui.update { it.copy(error = "Connection unavailable.") }
            }
        }
    }

    fun logout(allDevices: Boolean) {
        if (_ui.value.busy) return
        launchWork {
            repository.logout(allDevices)
            activeResetGrant = null
            _ui.value = AuthUiState()
            _nav.value = AuthNavEvent.ToSignIn
        }
    }

    internal val hasResetGrant: Boolean get() = activeResetGrant != null

    fun clearSecretsOnLeave() {
        activeJob?.cancel()
        activeResetGrant = null
        _nav.value = null
        _ui.update {
            it.copy(password = "", newPassword = "", otpCode = "", busy = false,
                adultConfirmed = false, termsAccepted = false, notice = null, error = null)
        }
    }

    private fun launchWork(block: suspend () -> Unit) {
        activeJob?.cancel()
        _ui.update { it.copy(busy = true, error = null, notice = null) }
        activeJob = viewModelScope.launch {
            try {
                block()
            } finally {
                _ui.update { it.copy(busy = false) }
            }
        }
    }

    private fun rateMessage(seconds: Long?): String =
        if (seconds != null) "Too many attempts. Try again in ${seconds}s."
        else "Service temporarily unavailable. Try again shortly."
}
