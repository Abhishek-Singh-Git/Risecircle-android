package dev.risecircle.shell.feature.proof

import android.graphics.Bitmap
import android.media.MediaPlayer
import android.view.SurfaceHolder
import android.view.SurfaceView
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.viewinterop.AndroidView
import dev.risecircle.shell.core.ui.PageStatus
import dev.risecircle.shell.core.ui.QuietAction
import dev.risecircle.shell.core.ui.RiseSpace
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

@Composable
internal fun ProofViewer(bytes: ByteArray, io: CoroutineDispatcher,
    rendered: () -> Unit, close: () -> Unit) {
    val view = LocalView.current
    var failed by remember(bytes) { mutableStateOf(false) }
    var shown by remember(bytes) { mutableStateOf(false) }
    val currentFrame by rememberUpdatedState(rendered)
    val once = remember(bytes) {
        {
            if (!shown && !failed && view.isShown && view.hasWindowFocus()) {
                shown = true
                currentFrame()
            }
        }
    }
    LaunchedEffect(bytes) {
        delay(60_000)
        close()
    }
    Column(Modifier.fillMaxSize().safeDrawingPadding().padding(RiseSpace.margin),
        verticalArrangement = Arrangement.spacedBy(RiseSpace.gap)) {
        QuietAction("Close Proof", action = close)
        if (failed) {
            PageStatus("Playback interrupted. You can appeal once the result is available.", true)
        } else if (isMp4(bytes)) {
            var player by remember(bytes) { mutableStateOf<MediaPlayer?>(null) }
            DisposableEffect(bytes) { onDispose { player?.release(); player = null } }
            AndroidView(modifier = Modifier.fillMaxWidth().weight(1f), factory = { context ->
                SurfaceView(context).apply {
                    setSecure(true)
                    contentDescription = "One-time video proof"
                    holder.addCallback(object : SurfaceHolder.Callback {
                        override fun surfaceCreated(holder: SurfaceHolder) {
                            if (shown || player != null) return
                            try {
                                val media = MediaPlayer()
                                player = media
                                media.setDisplay(holder)
                                media.setDataSource(MemoryMedia(bytes))
                                media.setOnInfoListener { _, what, _ ->
                                    if (what == MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START) once()
                                    false
                                }
                                media.setOnErrorListener { _, _, _ -> failed = true; true }
                                media.setOnPreparedListener { if (player === it) it.start() }
                                media.setOnCompletionListener { close() }
                                media.prepareAsync()
                            } catch (_: Exception) { failed = true }
                        }
                        override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) = Unit
                        override fun surfaceDestroyed(holder: SurfaceHolder) {
                            player?.release()
                            player = null
                        }
                    })
                }
            })
        } else {
            var bitmap by remember(bytes) { mutableStateOf<Bitmap?>(null) }
            LaunchedEffect(bytes) {
                bitmap = withContext(io) { try { decodeFrame(bytes) } catch (_: RuntimeException) { null } }
                if (bitmap == null) failed = true
            }
            val frame = bitmap
            if (frame == null) PageStatus("Opening proof…")
            else {
                val image = remember(frame) { frame.asImageBitmap() }
                val drawn = remember(frame) { java.util.concurrent.atomic.AtomicBoolean() }
                Image(image, "One-time image proof", Modifier.fillMaxWidth().weight(1f).drawWithContent {
                    drawContent()
                    if (drawn.compareAndSet(false, true)) {
                        view.viewTreeObserver.registerFrameCommitCallback { view.post { once() } }
                        view.postInvalidateOnAnimation()
                    }
                })
            }
        }
    }
}
