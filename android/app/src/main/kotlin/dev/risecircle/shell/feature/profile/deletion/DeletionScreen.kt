package dev.risecircle.shell.feature.profile.deletion

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import dev.risecircle.shell.core.ui.CircleMark
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PageTitle
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.RiseSpace
import dev.risecircle.shell.core.ui.SectionTitle
import dev.risecircle.shell.core.ui.localTimestamp

@Composable
fun DeletionScreen(
    state: DeletionUiState,
    onRetryImpact: () -> Unit,
    onOpenCircle: (String) -> Unit,
    onPassword: (String) -> Unit,
    onConfirmToggle: (Boolean) -> Unit,
    onSubmitDeletion: () -> Unit,
    onCheckStatus: () -> Unit,
    onDoneAfterAccepted: () -> Unit,
    onBack: () -> Unit
) {
    val scroll = rememberScrollState()
    val receipt = state.receipt
    val impact = state.impact
    val busy = when {
        state.submitting -> "Sending your request…"
        state.checkingStatus -> "Checking erasure status…"
        state.loadingImpact -> "Checking your account and circle ownership…"
        else -> null
    }
    // A change of step or an error must be visible even after submitting below the fold.
    LaunchedEffect(receipt != null, busy, state.error) {
        if (receipt != null || busy != null || state.error != null) scroll.scrollTo(0)
    }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().imePadding()
                .verticalScroll(scroll).padding(RiseSpace.margin),
            verticalArrangement = Arrangement.spacedBy(RiseSpace.inset)
        ) {
            CircleMark()
            PageTitle(if (receipt == null) "Delete account" else "Deletion receipt")
            if (busy != null) PageStatus(busy, modifier = Modifier.testTag("deletion_busy"))
            state.error?.let { PageStatus(it, failure = true, modifier = Modifier.testTag("deletion_error")) }
            state.notice?.let { PageStatus(it, modifier = Modifier.testTag("deletion_notice")) }

            when {
                receipt != null -> ReceiptDetails(receipt, state.checkingStatus, onCheckStatus, onDoneAfterAccepted)
                state.submitting -> QuietText("Keep this screen open for your one-time receipt.")
                state.loadingImpact -> SecondaryAction("Back", onBack)
                impact == null -> {
                    if (state.error == null) QuietText("Check what will change before you decide.")
                    SecondaryAction("Retry loading impact", onRetryImpact, Modifier.testTag("deletion_retry_impact"))
                    SecondaryAction("Back", onBack)
                }
                !impact.canDelete || impact.ownedCircles.isNotEmpty() -> {
                    OwnershipBlockers(impact, onOpenCircle, onRetryImpact)
                    SecondaryAction("Back", onBack)
                }
                else -> {
                    DeletionForm(state, onPassword, onConfirmToggle, onSubmitDeletion)
                    SecondaryAction("Cancel", onBack)
                }
            }
        }
    }
}

@Composable
private fun OwnershipBlockers(impact: DeletionImpactDto, open: (String) -> Unit, retry: () -> Unit) {
    if (impact.ownedCircles.isEmpty()) {
        SectionTitle("Deletion is unavailable")
        QuietText("We couldn’t confirm that you can delete this account. Check again before continuing.")
    } else {
        SectionTitle("Transfer or disband these circles first")
        QuietText("Choose a new owner to keep a circle going. Disbanding it ends the circle for everyone.")
        for (circle in impact.ownedCircles) {
            HorizontalDivider()
            Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
                val count = circle.memberCount
                Text("$count " + if (count == 1) "member" else "members",
                    style = MaterialTheme.typography.bodyMedium)
                SecondaryAction("Manage ${circle.name}", { open(circle.circleId) },
                    Modifier.testTag("blocker_circle_${circle.circleId}"))
            }
        }
    }
    SecondaryAction("Check again", retry, Modifier.testTag("deletion_retry_impact"))
    DeleteAction(enabled = false, submit = {})
}

@Composable
private fun DeletionForm(
    state: DeletionUiState,
    password: (String) -> Unit,
    confirm: (Boolean) -> Unit,
    submit: () -> Unit
) {
    val focus = LocalFocusManager.current
    Text("This is permanent. Here’s what happens when your request is accepted.",
        style = MaterialTheme.typography.bodyLarge)
    Column(verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
        SectionTitle("Right away")
        QuietText("You’ll be signed out on every device. Notifications stop and you lose access to your account.")
        HorizontalDivider(Modifier.padding(vertical = RiseSpace.gap))
        SectionTitle("What will be deleted")
        QuietText("Your profile, private goals, logs, messages and media will be removed, along with your agreements, rituals and competition progress.")
        QuietText("Removal can take up to 24 hours. You’ll get a private receipt to check progress.")
    }
    HorizontalDivider()
    SectionTitle("Confirm your choice")
    OutlinedTextField(
        value = state.password, onValueChange = password,
        label = { Text("Current password") }, singleLine = true,
        shape = MaterialTheme.shapes.medium,
        visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
        modifier = Modifier.fillMaxWidth().testTag("deletion_password")
    )
    Row(
        Modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
            .toggleable(value = state.confirmedIrreversible, role = Role.Checkbox, onValueChange = confirm)
            .testTag("deletion_confirm_checkbox"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(RiseSpace.inset)
    ) {
        Checkbox(checked = state.confirmedIrreversible, onCheckedChange = null)
        Text("I understand account deletion is permanent and irreversible.",
            Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
    }
    DeleteAction(state.password.isNotEmpty() && state.confirmedIrreversible) {
        focus.clearFocus()
        submit()
    }
}

@Composable
private fun DeleteAction(enabled: Boolean, submit: () -> Unit) {
    Button(
        onClick = submit, enabled = enabled,
        colors = ButtonDefaults.buttonColors(
            containerColor = MaterialTheme.colorScheme.error,
            contentColor = MaterialTheme.colorScheme.onError
        ),
        shape = MaterialTheme.shapes.medium,
        modifier = Modifier.fillMaxWidth().heightIn(min = RiseSpace.target).testTag("deletion_submit")
    ) { Text("Permanently delete account") }
}

@Composable
private fun ReceiptDetails(
    receipt: DeletionReceiptDto, checking: Boolean, check: () -> Unit, done: () -> Unit
) {
    val status = when (receipt.status) {
        "pending" -> "Waiting for erasure"
        "running" -> "Erasure in progress"
        "completed" -> "Erasure complete"
        else -> "Erasure status unavailable"
    }
    Text(status, Modifier.testTag("deletion_status").semantics {
        heading()
        liveRegion = LiveRegionMode.Polite
    }, style = MaterialTheme.typography.headlineSmall)
    if (receipt.status == "completed") {
        receipt.completedAt?.let { QuietText("Completed · " + localTimestamp(it)) }
    }
    val token = receipt.receiptToken?.takeIf { it.isNotBlank() }
    if (token != null) {
        QuietText("Save this code privately before leaving. RiseCircle won’t show it again after you leave or the app closes.")
        // The credential is deliberately outside the status live region.
        Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.medium,
            color = MaterialTheme.colorScheme.surfaceVariant) {
            Text(token, Modifier.padding(RiseSpace.inset).testTag("deletion_receipt_token"),
                style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurface)
        }
    } else {
        QuietText("No receipt code is available to check for updates.")
    }
    QuietText("Receipt expires · " + localTimestamp(receipt.expiresAt))
    SecondaryAction("Check erasure status", check, Modifier.testTag("deletion_check_status"),
        enabled = !checking && token != null)
    Button(onClick = done, shape = MaterialTheme.shapes.medium,
        modifier = Modifier.fillMaxWidth().heightIn(min = RiseSpace.target).testTag("deletion_done")
    ) { Text("Back to sign in") }
}

@Composable
private fun SecondaryAction(label: String, action: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    OutlinedButton(onClick = action, enabled = enabled, shape = MaterialTheme.shapes.medium,
        modifier = modifier.fillMaxWidth().heightIn(min = RiseSpace.target)
    ) { Text(label) }
}
