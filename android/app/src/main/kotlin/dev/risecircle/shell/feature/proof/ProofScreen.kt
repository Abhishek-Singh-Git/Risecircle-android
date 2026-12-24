package dev.risecircle.shell.feature.proof

import android.app.Activity
import android.content.ContextWrapper
import android.view.WindowManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LifecycleResumeEffect
import dev.risecircle.shell.core.ui.JournalPage
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.PrimaryAction
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.QuietText
import dev.risecircle.shell.core.ui.SectionTitle
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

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
    modifier: Modifier = Modifier,
    io: CoroutineDispatcher = Dispatchers.IO,
    invalid: () -> Unit = onPickerCancelled,
    refresh: () -> Unit = {},
    vote: ((String) -> Unit)? = null,
    submit: ((String) -> Unit)? = null
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var reading by remember { mutableStateOf(false) }
    var priorView by remember(attemptId) { mutableStateOf(false) }
    var decision by remember { mutableStateOf<String?>(null) }
    val video = state.selectedKind == ProofCaptureKind.SHORT_VIDEO
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri == null) onPickerCancelled() else scope.launch {
            reading = true
            val selected = withContext(io) { readSelection(context.contentResolver, uri, video) }
            reading = false
            if (selected == null) invalid() else onUploadSynthetic(selected.first, selected.second)
        }
    }
    if (isReviewer) {
        val window = remember(context) {
            generateSequence(context) { (it as? ContextWrapper)?.baseContext }.filterIsInstance<Activity>().firstOrNull()?.window
        }
        DisposableEffect(window) {
            val flag = WindowManager.LayoutParams.FLAG_SECURE
            val owned = window != null && (window.attributes.flags and flag) == 0
            if (owned) window?.addFlags(flag)
            onDispose { if (owned) window?.clearFlags(flag) }
        }
        LifecycleResumeEffect(attemptId) { onPauseOrDispose { onDisposeViewer() } }
        val grant = state.activeGrantId
        val bytes = state.transientBytes
        if (state.isViewing && grant != null && bytes != null) {
            if (window != null) ProofViewer(bytes, io, { onFirstFrameRendered(grant) }, onDisposeViewer)
            else QuietAction("Close Proof", action = onDisposeViewer)
            return
        }
    }
    JournalPage(if (isReviewer) "One-Time Proof Review" else "Submit Proof", null, onBack, modifier) {
        state.error?.let { item { PageStatus(it, true) } }
        if (reading || state.loading) { item { PageStatus("Checking proof…") }; return@JournalPage }
        if (isReviewer) {
            item {
                if (state.verdict != null) PageStatus("Result · ${state.verdict.replace('_', ' ')}")
                else if (!state.viewConsumed) {
                    QuietText("Opens once. Leaving or rotating closes it. Screen capture is restricted. An interruption may prevent another view.")
                    PrimaryAction("Tap to View Proof Once") { onOpenOneTimeProof(attemptId) }
                    if (vote != null && !priorView) QuietAction("Already viewed? Continue to decision") { priorView = true }
                } else {
                    PageStatus(when {
                        state.confirmed -> "View confirmed. You can now decide."
                        state.confirmationUncertain -> "View confirmation uncertain. The server will check your decision."
                        else -> "One-time access used. An interrupted view can be appealed after resolution."
                    })
                }
            }
            if (vote != null && state.verdict == null && (state.viewConsumed || priorView)) item {
                SectionTitle("Your decision")
                QuietText("Only a confirmed view permits a decision. After 12 hours without one, the result is an unreviewed pass.")
                val selected = decision
                if (selected == null) {
                    QuietAction("Pass") { decision = "pass" }
                    QuietAction("Fail") { decision = "fail" }
                } else {
                    QuietAction("Confirm $selected") { decision = null; vote(selected) }
                    QuietAction("Go back") { decision = null }
                }
            }
        } else {
            item {
                QuietText("One JPEG or PNG up to 8 MiB and 20 MP, or H.264 MP4 up to 25 MiB and 10 seconds.")
                state.submissionState?.let { PageStatus("Submitted · review due ${state.reviewDueAt}") }
                state.uploadState?.let { PageStatus("Upload · ${it.replace('_', ' ')}") }
                if (state.submissionState == null) {
                    val asset = state.readyAssetId
                    if (state.uploadState == "ready" && asset != null && submit != null) {
                        QuietText("Your proof is ready. Submit it before the deadline to start the 12-hour review.")
                        PrimaryAction("Submit proof for review") { submit(asset) }
                    } else {
                        QuietText("Uploading checks your file privately. Submit it after validation to start the review.")
                        if (state.intentId != null) QuietAction("Check upload status", action = refresh)
                    }
                    if (state.intentId == null || state.uploadState in setOf("rejected", "expired", "deleted")) {
                        QuietAction(if (video) "Video · Switch to image" else "Image · Switch to video") {
                            onSelectKind(if (video) ProofCaptureKind.PHOTO else ProofCaptureKind.SHORT_VIDEO)
                        }
                        PrimaryAction("Choose and upload for validation") {
                            picker.launch(PickVisualMediaRequest(if (video) ActivityResultContracts.PickVisualMedia.VideoOnly
                                else ActivityResultContracts.PickVisualMedia.ImageOnly))
                        }
                    }
                }
            }
        }
    }
}
