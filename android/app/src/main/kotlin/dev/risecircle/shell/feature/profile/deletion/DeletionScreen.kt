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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.error
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import dev.risecircle.shell.core.ui.CircleMark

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
            CircleMark()
            Text(
                text = "Delete account",
                style = MaterialTheme.typography.headlineLarge,
                color = MaterialTheme.colorScheme.onBackground,
                modifier = Modifier.semantics { heading() }
            )
            Text(
                text = "Deleting your account revokes all sessions and push tokens immediately, removes your profile and private data, and cannot be undone.",
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (state.loadingImpact || state.submitting || state.checkingStatus) {
                LinearProgressIndicator(Modifier.fillMaxWidth().testTag("deletion_busy"))
            }

            state.notice?.let { message ->
                Surface(
                    color = MaterialTheme.colorScheme.primaryContainer,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }
                ) {
                    Text(
                        text = message,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier.padding(16.dp).testTag("deletion_notice")
                    )
                }
            }

            state.error?.let { err ->
                Surface(
                    color = MaterialTheme.colorScheme.errorContainer,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().semantics {
                        liveRegion = LiveRegionMode.Polite
                        error(err)
                    }
                ) {
                    Text(
                        text = err,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onErrorContainer,
                        modifier = Modifier.padding(16.dp).testTag("deletion_error")
                    )
                }
            }

            val receipt = state.receipt
            if (receipt != null) {
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = "Status: ${receipt.status}",
                    style = MaterialTheme.typography.headlineSmall,
                    color = MaterialTheme.colorScheme.onBackground,
                    modifier = Modifier.testTag("deletion_status")
                )
                receipt.receiptToken?.let { token ->
                    Text(
                        text = "Save this receipt token now. It is shown only once:",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Text(
                        text = token,
                        style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.onBackground,
                        modifier = Modifier.testTag("deletion_receipt_token")
                    )
                }
                Text(
                    text = "Receipt expires at: ${receipt.expiresAt}",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                OutlinedButton(
                    onClick = onCheckStatus,
                    enabled = !state.checkingStatus && receipt.receiptToken != null,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("deletion_check_status")
                ) {
                    Text("Check erasure status")
                }
                Button(
                    onClick = onDoneAfterAccepted,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("deletion_done")
                ) {
                    Text("Back to sign in")
                }
                return@Column
            }

            val impact = state.impact
            if (impact == null) {
                if (!state.loadingImpact) {
                    OutlinedButton(
                        onClick = onRetryImpact,
                        shape = MaterialTheme.shapes.medium,
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("deletion_retry_impact")
                    ) {
                        Text("Retry loading impact")
                    }
                }
                OutlinedButton(
                    onClick = onBack,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) {
                    Text("Back")
                }
                return@Column
            }

            if (impact.ownedCircles.isNotEmpty() || !impact.canDelete) {
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = "Transfer or disband these circles first",
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.semantics { heading() }
                )
                impact.ownedCircles.forEach { circle ->
                    Column(
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(
                            text = "${circle.name} (${circle.memberCount} member${if (circle.memberCount == 1) "" else "s"})",
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.onBackground
                        )
                        OutlinedButton(
                            onClick = { onOpenCircle(circle.circleId) },
                            shape = MaterialTheme.shapes.medium,
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(min = 48.dp)
                                .testTag("blocker_circle_${circle.circleId}")
                        ) {
                            Text("Manage ${circle.name}")
                        }
                    }
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                }
                Button(
                    onClick = onSubmitDeletion,
                    enabled = false,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("deletion_submit")
                ) {
                    Text("Delete account")
                }
                OutlinedButton(
                    onClick = onBack,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) {
                    Text("Back")
                }
                return@Column
            }

            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            Text(
                text = "What will be deleted",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onBackground,
                modifier = Modifier.semantics { heading() }
            )
            Text(
                text = "• Credentials, active sessions, and push token bindings\n• Private goals, logs, messages, and pending media intents\n• Competition balances, rituals, and accountability contracts",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            OutlinedTextField(
                value = state.password,
                onValueChange = onPassword,
                label = { Text("Current password") },
                singleLine = true,
                shape = MaterialTheme.shapes.medium,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Password,
                    imeAction = ImeAction.Done
                ),
                modifier = Modifier.fillMaxWidth().testTag("deletion_password")
            )

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 48.dp)
                    .toggleable(
                        value = state.confirmedIrreversible,
                        role = Role.Checkbox,
                        onValueChange = onConfirmToggle
                    )
                    .testTag("deletion_confirm_checkbox"),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Checkbox(checked = state.confirmedIrreversible, onCheckedChange = null)
                Text(
                    text = "I understand account deletion is permanent and irreversible.",
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.padding(start = 8.dp)
                )
            }

            Button(
                onClick = onSubmitDeletion,
                enabled = !state.submitting && state.password.isNotEmpty() && state.confirmedIrreversible,
                colors = ButtonDefaults.buttonColors(
                    containerColor = MaterialTheme.colorScheme.error,
                    contentColor = MaterialTheme.colorScheme.onError
                ),
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("deletion_submit")
            ) {
                Text("Permanently delete account")
            }

            OutlinedButton(
                onClick = onBack,
                enabled = !state.submitting,
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            ) {
                Text("Cancel")
            }
        }
    }
}
