package dev.risecircle.shell.feature.proof

import android.app.Activity
import android.view.WindowManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

@Composable
fun ProofScreen(
    state: ProofUiState,
    attemptId: String,
    isReviewer: Boolean,
    onSelectKind: (ProofCaptureKind) -> Unit,
    onPickerCancelled: () -> Unit,
    onUploadSynthetic: (mime: String, bytes: ByteArray) -> Unit,
    onOpenOneTimeProof: (String) -> Unit,
    onFirstFrameRendered: (String) -> Unit,
    onDisposeViewer: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier
) {
    val view = LocalView.current
    val context = LocalContext.current

    // Enforce FLAG_SECURE while viewing transient one-time proof
    DisposableEffect(state.isViewing) {
        val window = (context as? Activity)?.window
        if (state.isViewing) {
            window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        }
        onDispose {
            window?.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
            if (state.isViewing) {
                onDisposeViewer()
            }
        }
    }

    LaunchedEffect(state.isViewing, state.activeGrantId) {
        val gid = state.activeGrantId
        if (state.isViewing && gid != null) {
            onFirstFrameRendered(gid)
        }
    }

    val picker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.PickVisualMedia()
    ) { uri ->
        if (uri == null) {
            onPickerCancelled()
        } else {
            // Synthetic-safe boundary: real media rollout gated
            onUploadSynthetic("image/jpeg", byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 0xE0.toByte()))
        }
    }

    Surface(modifier = modifier.padding(24.dp)) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                text = if (isReviewer) "One-Time Proof Review" else "Submit Proof",
                style = MaterialTheme.typography.titleLarge
            )
            Text(
                text = "Screenshots and screen capture are blocked while viewing, though user-owned originals remain outside app control.",
                style = MaterialTheme.typography.bodySmall
            )

            if (!isReviewer) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = { onSelectKind(ProofCaptureKind.PHOTO) },
                        modifier = Modifier.heightIn(min = 48.dp)
                    ) { Text("Photo") }
                    OutlinedButton(
                        onClick = { onSelectKind(ProofCaptureKind.SCREENSHOT) },
                        modifier = Modifier.heightIn(min = 48.dp)
                    ) { Text("Screenshot") }
                    OutlinedButton(
                        onClick = { onSelectKind(ProofCaptureKind.SHORT_VIDEO) },
                        modifier = Modifier.heightIn(min = 48.dp)
                    ) { Text("Video") }
                }
                Button(
                    onClick = {
                        val mediaType = if (state.selectedKind == ProofCaptureKind.SHORT_VIDEO) {
                            ActivityResultContracts.PickVisualMedia.VideoOnly
                        } else {
                            ActivityResultContracts.PickVisualMedia.ImageOnly
                        }
                        picker.launch(PickVisualMediaRequest(mediaType))
                    },
                    enabled = !state.loading,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                ) {
                    Text("Choose from Photo Picker")
                }
                state.uploadState?.let {
                    Text(text = "Upload status: $it", style = MaterialTheme.typography.bodyMedium)
                }
                state.submissionState?.let {
                    Text(
                        text = "Submission: $it (review due: ${state.reviewDueAt ?: "12h"})",
                        style = MaterialTheme.typography.bodyMedium
                    )
                }
            } else {
                if (state.isViewing && state.transientBytes != null) {
                    Text(
                        text = "Transient Proof Stream (${state.transientBytes.size} bytes) — No seek, no cache",
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.semantics {
                            contentDescription = "Transient proof stream open"
                        }
                    )
                    if (state.confirmationUncertain) {
                        Text(
                            text = "Confirmation pending — server will purge after lease expiry.",
                            style = MaterialTheme.typography.bodySmall
                        )
                    }
                    Button(
                        onClick = onDisposeViewer,
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    ) {
                        Text("Close Proof")
                    }
                } else {
                    Button(
                        onClick = { onOpenOneTimeProof(attemptId) },
                        enabled = !state.loading && !state.viewConsumed,
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    ) {
                        Text(if (state.viewConsumed) "Proof Already Viewed" else "Tap to View Proof Once")
                    }
                }
            }

            state.error?.let { err ->
                Text(text = err, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            }

            OutlinedButton(
                onClick = onBack,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            ) {
                Text("Back")
            }
        }
    }
}
