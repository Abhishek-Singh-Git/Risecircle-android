package dev.risecircle.shell.feature.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.R
import dev.risecircle.shell.core.network.MeProfileResponse
import dev.risecircle.shell.core.session.SessionState
import dev.risecircle.shell.core.ui.CircleMark
import dev.risecircle.shell.core.ui.MagneticButton
import dev.risecircle.shell.core.ui.PageLink
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.LANDSCAPE_TEXT_FRACTION
import dev.risecircle.shell.core.ui.PageTitle
import dev.risecircle.shell.core.ui.landscapeBody
import dev.risecircle.shell.core.ui.landscapeShade
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle

@Composable
private fun AuthMark(openLab: (() -> Unit)?) {
    val large = LocalDensity.current.fontScale > 1.2f
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
        CircleMark()
        if (!large || openLab == null) {
            Text("RiseCircle", Modifier.weight(1f), style = MaterialTheme.typography.titleLarge,
                color = MaterialTheme.colorScheme.primary)
        }
        if (openLab != null) {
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
    welcome: Boolean = false,
    back: (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit
) {
    if (back != null) BackHandler { back() }
    val scroll = rememberScrollState()
    val banner = ui.notice ?: sessionNotice
    LaunchedEffect(ui.error, banner) {
        if (ui.error != null || banner != null) scroll.scrollTo(0)
    }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().imePadding()
                .verticalScroll(scroll).padding(RiseSpace.margin),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)
        ) {
            AuthMark(openLab)
            if (welcome && LocalDensity.current.fontScale <= 1.2f) {
                Box(Modifier.fillMaxWidth().heightIn(min = 104.dp).clip(MaterialTheme.shapes.large)
                    .background(Color(0xFF224936))) {
                    Image(painterResource(R.drawable.rise_circle), null, Modifier.matchParentSize(),
                        alignment = Alignment.BottomEnd, contentScale = ContentScale.FillHeight)
                    Box(Modifier.matchParentSize().background(landscapeShade()))
                    Text("Better\ntogether", Modifier.align(Alignment.CenterStart)
                        .fillMaxWidth(LANDSCAPE_TEXT_FRACTION).padding(start = 20.dp, top = 8.dp, bottom = 8.dp),
                        style = MaterialTheme.typography.headlineSmall, color = landscapeBody)
                }
            }
            PageTitle(title, subtitle)
            if (ui.busy) PageStatus("Working on it…", modifier = Modifier.testTag("auth_busy"))
            if (banner != null && ui.error == null && !ui.busy) {
                PageStatus(banner, modifier = Modifier.testTag("auth_notice"))
            }
            ui.error?.let { PageStatus(it, failure = true, modifier = Modifier.testTag("auth_error")) }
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
    val large = LocalDensity.current.fontScale > 1.2f
    val toggle: @Composable () -> Unit = {
        val action = if (visible) "Hide" else "Show"
        TextButton(
            onClick = { visible = !visible },
            modifier = Modifier.heightIn(min = RiseSpace.target).semantics { contentDescription = "$action password" }
        ) { Text(if (large) "$action password" else action) }
    }
    Column {
        OutlinedTextField(
            value = value, onValueChange = onValueChange, label = { Text(label) },
            singleLine = true, shape = MaterialTheme.shapes.medium,
            visualTransformation = if (visible) VisualTransformation.None else PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
            trailingIcon = if (large) null else toggle,
            modifier = Modifier.fillMaxWidth().testTag(tag)
        )
        if (large) toggle()
    }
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
        subtitle = "Sign in with your verified email.",
        welcome = true,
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
        MagneticButton("Sign in", onSignIn, Modifier.fillMaxWidth(), enabled = !ui.busy)
        Column(Modifier.fillMaxWidth()) {
            TextButton(
                onClick = onGoSignUp, enabled = !ui.busy,
                modifier = Modifier.heightIn(min = 48.dp).testTag("go_signup")
            ) {
                Text("Create account")
            }
            TextButton(
                onClick = onGoRecover, enabled = !ui.busy,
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
        subtitle = "Choose a name your friends will recognise. We’ll send a code to verify your email.",
        ui = ui,
        back = onBack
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
            label = "Password",
            tag = "signup_password"
        )
        Text("Use 15–128 characters for your password.", style = MaterialTheme.typography.bodyMedium)
        OutlinedTextField(
            value = ui.zone,
            onValueChange = onZone,
            label = { Text("Time zone") },
            supportingText = { Text("For example, Asia/Kolkata") },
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
        Text(
            "Test accounts only. This development build doesn’t include the full terms.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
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
        MagneticButton("Create account", onSubmit, Modifier.fillMaxWidth(), enabled = !ui.busy)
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
        ui = ui,
        back = onBack
    ) {
        OutlinedTextField(
            value = ui.otpCode,
            onValueChange = onCode,
            label = { Text("Email code") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(
                keyboardType = KeyboardType.Number,
                imeAction = ImeAction.Done
            ),
            modifier = Modifier.fillMaxWidth().testTag("otp_code")
        )
        MagneticButton("Verify email", onVerify, Modifier.fillMaxWidth(), enabled = !ui.busy)
        Column(Modifier.fillMaxWidth()) {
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
        ui = ui,
        back = onBack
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
        MagneticButton("Send reset code", onSend, Modifier.fillMaxWidth(), enabled = !ui.busy)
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
        ui = ui,
        back = onBack
    ) {
        OutlinedTextField(
            value = ui.otpCode,
            onValueChange = onCode,
            label = { Text("Reset code") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            modifier = Modifier.fillMaxWidth().testTag("recover_code")
        )
        MagneticButton("Verify code", onVerify, Modifier.fillMaxWidth(), enabled = !ui.busy)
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
        ui = ui,
        back = onCancel
    ) {
        Text("Use 15–128 characters.", style = MaterialTheme.typography.bodyMedium)
        SecretField(
            value = ui.newPassword,
            onValueChange = onNewPassword,
            label = "New password",
            tag = "recover_new_password"
        )
        MagneticButton("Update password", onConfirm, Modifier.fillMaxWidth(), enabled = !ui.busy)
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
    openLab: (() -> Unit)? = null,
    openInbox: (() -> Unit)? = null,
    openPreferences: (() -> Unit)? = null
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
            if (busy) PageStatus("Signing out…")
            ProfileRow("Email", profile.email)
            ProfileRow("Time zone", profile.zone)
            ProfileRow("Account status", profile.state)
            SectionTitle("Your space")
            if (openInbox != null) PageLink("Inbox", openInbox, "Private updates from your circles")
            if (openPreferences != null) PageLink("Notifications", openPreferences, "Push categories and quiet hours")
            PageLink("Circles", onOpenCircles)
            PageLink("Blocked people", onOpenBlocked)
            SectionTitle("Your account")
            MagneticButton("Sign out", onLogout, Modifier.fillMaxWidth(), enabled = !busy)
            var confirmAll by remember { mutableStateOf(false) }
            if (confirmAll) {
                AlertDialog(
                    onDismissRequest = { confirmAll = false },
                    title = { Text("Sign out everywhere?") },
                    text = { Text("You’ll need to sign in again on each device, including this one.") },
                    confirmButton = {
                        TextButton(onClick = { confirmAll = false; onLogoutAll() }, enabled = !busy) {
                            Text("Sign out everywhere")
                        }
                    },
                    dismissButton = { TextButton(onClick = { confirmAll = false }) { Text("Cancel") } }
                )
            }
            OutlinedButton(
                onClick = { confirmAll = true },
                enabled = !busy,
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("logout_all")
            ) {
                Text("Sign out all devices")
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            Text("Review what will be removed before you decide. Opening this page won’t delete anything.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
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
