package dev.risecircle.shell.feature.auth

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import dev.risecircle.shell.R
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.error
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.CircleMark
import dev.risecircle.shell.core.ui.PrimaryAction

@Composable
private fun AuthMark(openLab: (() -> Unit)?) {
    if (openLab == null) {
        CircleMark()
    } else {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween) {
            CircleMark()
            TextButton(onClick = openLab, modifier = Modifier.heightIn(min = 48.dp).testTag("open_lab")) {
                Text(stringResource(R.string.open_lab))
            }
        }
    }
}

@Composable
private fun AuthPage(
    title: String,
    subtitle: String,
    ui: AuthUiState,
    sessionNotice: String? = null,
    openLab: (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit
) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .safeDrawingPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            AuthMark(openLab)
            Text(
                text = title,
                style = MaterialTheme.typography.headlineLarge,
                color = MaterialTheme.colorScheme.onBackground,
                modifier = Modifier.semantics { heading() }
            )
            Text(
                text = subtitle,
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            if (ui.busy) {
                LinearProgressIndicator(Modifier.fillMaxWidth().testTag("auth_busy"))
            }
            val banner = ui.notice ?: sessionNotice
            if (banner != null) {
                Surface(
                    color = MaterialTheme.colorScheme.primaryContainer,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }
                ) {
                    Text(
                        text = banner,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier.padding(16.dp).testTag("auth_notice")
                    )
                }
            }
            val errorMessage = ui.error
            if (errorMessage != null) {
                Surface(
                    color = MaterialTheme.colorScheme.errorContainer,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().semantics {
                        liveRegion = LiveRegionMode.Polite
                        error(errorMessage)
                    }
                ) {
                    Text(
                        text = errorMessage,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onErrorContainer,
                        modifier = Modifier.padding(16.dp).testTag("auth_error")
                    )
                }
            }
            content()
        }
    }
}

@Composable
private fun SecretField(
    value: String,
    onValueChange: (String) -> Unit,
    label: String,
    tag: String
) {
    var visible by remember { mutableStateOf(false) }
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label) },
        singleLine = true,
        shape = MaterialTheme.shapes.medium,
        visualTransformation = if (visible) VisualTransformation.None else PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(
            keyboardType = KeyboardType.Password,
            imeAction = ImeAction.Done
        ),
        trailingIcon = {
            TextButton(
                onClick = { visible = !visible },
                modifier = Modifier.heightIn(min = 48.dp)
            ) {
                Text(if (visible) "Hide" else "Show")
            }
        },
        modifier = Modifier.fillMaxWidth().testTag(tag)
    )
}

@Composable
fun SignInScreen(
    ui: AuthUiState,
    sessionState: SessionState,
    onEmail: (String) -> Unit,
    onPassword: (String) -> Unit,
    onSignIn: () -> Unit,
    onGoSignUp: () -> Unit,
    onGoRecover: () -> Unit,
    openLab: (() -> Unit)? = null
) {
    val sessionNotice = (sessionState as? SessionState.SignedOut)?.notice
    AuthPage(
        title = "Welcome back",
        subtitle = "Sign in to your circle with your verified email.",
        ui = ui,
        sessionNotice = sessionNotice,
        openLab = openLab
    ) {
        OutlinedTextField(
            value = ui.email,
            onValueChange = onEmail,
            label = { Text("Email") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(
                keyboardType = KeyboardType.Email,
                imeAction = ImeAction.Next
            ),
            modifier = Modifier.fillMaxWidth().testTag("signin_email")
        )
        SecretField(
            value = ui.password,
            onValueChange = onPassword,
            label = "Password",
            tag = "signin_password"
        )
        PrimaryAction("Sign in") {
            if (!ui.busy) onSignIn()
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            TextButton(
                onClick = onGoSignUp,
                modifier = Modifier.heightIn(min = 48.dp).testTag("go_signup")
            ) {
                Text("Create account")
            }
            TextButton(
                onClick = onGoRecover,
                modifier = Modifier.heightIn(min = 48.dp).testTag("go_recover")
            ) {
                Text("Forgot password?")
            }
        }
    }
}

@Composable
fun SignUpScreen(
    ui: AuthUiState,
    onDisplayName: (String) -> Unit,
    onEmail: (String) -> Unit,
    onPassword: (String) -> Unit,
    onZone: (String) -> Unit,
    onAdult: (Boolean) -> Unit,
    onTerms: (Boolean) -> Unit,
    onSubmit: () -> Unit,
    onBack: () -> Unit
) {
    AuthPage(
        title = "Create account",
        subtitle = "Start with your name, verified email, and local timezone.",
        ui = ui
    ) {
        OutlinedTextField(
            value = ui.displayName,
            onValueChange = onDisplayName,
            label = { Text("Display name") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            modifier = Modifier.fillMaxWidth().testTag("signup_name")
        )
        OutlinedTextField(
            value = ui.email,
            onValueChange = onEmail,
            label = { Text("Email") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
            modifier = Modifier.fillMaxWidth().testTag("signup_email")
        )
        SecretField(
            value = ui.password,
            onValueChange = onPassword,
            label = "Password (15+ characters)",
            tag = "signup_password"
        )
        OutlinedTextField(
            value = ui.zone,
            onValueChange = onZone,
            label = { Text("Timezone (IANA)") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            modifier = Modifier.fillMaxWidth().testTag("signup_zone")
        )
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = 48.dp)
                .toggleable(
                    value = ui.adultConfirmed,
                    role = Role.Checkbox,
                    onValueChange = onAdult
                )
                .testTag("signup_adult"),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Checkbox(checked = ui.adultConfirmed, onCheckedChange = null)
            Text(
                "I confirm I am 18 or older",
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.padding(start = 8.dp)
            )
        }
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = 48.dp)
                .toggleable(
                    value = ui.termsAccepted,
                    role = Role.Checkbox,
                    onValueChange = onTerms
                )
                .testTag("signup_terms"),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Checkbox(checked = ui.termsAccepted, onCheckedChange = null)
            Text(
                "I accept the RiseCircle terms (2026-12-01)",
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.padding(start = 8.dp)
            )
        }
        PrimaryAction("Create account") {
            if (!ui.busy) onSubmit()
        }
        OutlinedButton(
            onClick = onBack,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
        ) {
            Text("Back to sign in")
        }
    }
}

@Composable
fun VerifyOtpScreen(
    ui: AuthUiState,
    onCode: (String) -> Unit,
    onVerify: () -> Unit,
    onResend: () -> Unit,
    onBack: () -> Unit
) {
    AuthPage(
        title = "Verify your email",
        subtitle = "Enter the 6-digit code sent to ${ui.email}.",
        ui = ui
    ) {
        OutlinedTextField(
            value = ui.otpCode,
            onValueChange = onCode,
            label = { Text("6-digit verification code") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(
                keyboardType = KeyboardType.Number,
                imeAction = ImeAction.Done
            ),
            modifier = Modifier.fillMaxWidth().testTag("otp_code")
        )
        PrimaryAction("Verify email") {
            if (!ui.busy) onVerify()
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            TextButton(
                onClick = onResend,
                enabled = !ui.busy,
                modifier = Modifier.heightIn(min = 48.dp).testTag("otp_resend")
            ) {
                Text("Resend code")
            }
            TextButton(
                onClick = onBack,
                modifier = Modifier.heightIn(min = 48.dp)
            ) {
                Text("Back")
            }
        }
    }
}

@Composable
fun RecoverRequestScreen(
    ui: AuthUiState,
    onEmail: (String) -> Unit,
    onSend: () -> Unit,
    onBack: () -> Unit
) {
    AuthPage(
        title = "Reset password",
        subtitle = "Enter your email to request a 6-digit recovery code.",
        ui = ui
    ) {
        OutlinedTextField(
            value = ui.email,
            onValueChange = onEmail,
            label = { Text("Email") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
            modifier = Modifier.fillMaxWidth().testTag("recover_email")
        )
        PrimaryAction("Send reset code") {
            if (!ui.busy) onSend()
        }
        OutlinedButton(
            onClick = onBack,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
        ) {
            Text("Back to sign in")
        }
    }
}

@Composable
fun RecoverVerifyScreen(
    ui: AuthUiState,
    onCode: (String) -> Unit,
    onVerify: () -> Unit,
    onBack: () -> Unit
) {
    AuthPage(
        title = "Enter reset code",
        subtitle = "Check ${ui.email} for a 6-digit recovery code.",
        ui = ui
    ) {
        OutlinedTextField(
            value = ui.otpCode,
            onValueChange = onCode,
            label = { Text("6-digit reset code") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            modifier = Modifier.fillMaxWidth().testTag("recover_code")
        )
        PrimaryAction("Verify code") {
            if (!ui.busy) onVerify()
        }
        OutlinedButton(
            onClick = onBack,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
        ) {
            Text("Back")
        }
    }
}

@Composable
fun RecoverConfirmScreen(
    ui: AuthUiState,
    onNewPassword: (String) -> Unit,
    onConfirm: () -> Unit,
    onCancel: () -> Unit
) {
    AuthPage(
        title = "Choose a new password",
        subtitle = "Updating your password signs out all existing devices.",
        ui = ui
    ) {
        SecretField(
            value = ui.newPassword,
            onValueChange = onNewPassword,
            label = "New password (15+ characters)",
            tag = "recover_new_password"
        )
        PrimaryAction("Update password") {
            if (!ui.busy) onConfirm()
        }
        OutlinedButton(
            onClick = onCancel,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
        ) {
            Text("Cancel")
        }
    }
}

@Composable
fun ProfileScreen(
    profile: MeProfileResponse,
    busy: Boolean,
    onLogout: () -> Unit,
    onLogoutAll: () -> Unit,
    onOpenCircles: () -> Unit = {},
    onOpenBlocked: () -> Unit = {},
    onOpenDeleteAccount: () -> Unit = {},
    openLab: (() -> Unit)? = null
) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .safeDrawingPadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            AuthMark(openLab)
            Text(
                text = profile.displayName,
                style = MaterialTheme.typography.headlineLarge,
                color = MaterialTheme.colorScheme.onBackground,
                modifier = Modifier.semantics { heading() }.testTag("profile_name")
            )
            Text(
                text = "Your account is active and verified.",
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            if (busy) {
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            ProfileRow("Email", profile.email)
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            ProfileRow("Timezone", profile.zone)
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            ProfileRow("Account status", profile.state)
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            Spacer(Modifier.height(8.dp))
            OutlinedButton(
                onClick = onOpenCircles,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            ) { Text("Circles") }
            OutlinedButton(
                onClick = onOpenBlocked,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            ) { Text("Blocked people") }
            PrimaryAction("Sign out") {
                if (!busy) onLogout()
            }
            OutlinedButton(
                onClick = onLogoutAll,
                enabled = !busy,
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("logout_all")
            ) {
                Text("Sign out all devices")
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            OutlinedButton(
                onClick = onOpenDeleteAccount,
                enabled = !busy,
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("open_delete_account")
            ) {
                Text("Delete account", color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
private fun ProfileRow(label: String, value: String) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onBackground
        )
    }
}
