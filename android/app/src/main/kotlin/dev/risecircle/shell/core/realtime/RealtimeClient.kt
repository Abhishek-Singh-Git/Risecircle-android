package dev.risecircle.shell.core.realtime

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.math.min
import kotlin.random.Random
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener

sealed interface RealtimeConnectionState {
    data object Disconnected : RealtimeConnectionState
    data object Connecting : RealtimeConnectionState
    data object Connected : RealtimeConnectionState
    data object SnapshotRequired : RealtimeConnectionState
}

@Singleton
class RealtimeClient @Inject constructor(
    private val syncApi: SyncApi,
    private val sessions: SessionManager,
    private val dispatchers: AppDispatchers
) {
    private val scope = CoroutineScope(SupervisorJob() + dispatchers.io)
    private val json = Json { ignoreUnknownKeys = true }
    private val wsClient: OkHttpClient = OkHttpClient.Builder()
        .pingInterval(25, TimeUnit.SECONDS)
        .readTimeout(35, TimeUnit.SECONDS)
        .build()

    private val _connectionState =
        MutableStateFlow<RealtimeConnectionState>(RealtimeConnectionState.Disconnected)
    val connectionState: StateFlow<RealtimeConnectionState> = _connectionState.asStateFlow()

    private val _hints = MutableSharedFlow<WsHintEvent>(extraBufferCapacity = 64)
    val hints: SharedFlow<WsHintEvent> = _hints.asSharedFlow()

    private val subscribedStreams = linkedSetOf<String>()
    private val cursors = mutableMapOf<String, Long>()
    private var activeSocket: WebSocket? = null
    private var runnerJob: Job? = null
    private var pongJob: Job? = null
    private var lastPongMs: Long = 0L

    fun startForeground(wsUrl: String = "wss://127.0.0.1:8443/v1/events") {
        if (runnerJob?.isActive == true) return
        runnerJob = scope.launch {
            var attempt = 0
            while (isActive) {
                val state = sessions.state.value
                if (state !is SessionState.Authenticated) {
                    disconnectSocket()
                    delay(1_000)
                    continue
                }
                _connectionState.value = RealtimeConnectionState.Connecting
                val bearerOutcome = sessions.withAuthenticatedCall { bearer ->
                    retrofit2.Response.success(bearer)
                }
                val bearer = (bearerOutcome as? Outcome.Received)?.value
                if (bearer == null) {
                    delay(backoffMillis(attempt++))
                    continue
                }
                val connected = openSocketAndWait(wsUrl, bearer)
                if (connected) {
                    attempt = 0
                } else {
                    attempt++
                }
                if (isActive) {
                    delay(backoffMillis(attempt))
                }
            }
        }
    }

    fun stopForeground() {
        runnerJob?.cancel()
        runnerJob = null
        disconnectSocket()
    }

    suspend fun subscribe(stream: String) = withContext(dispatchers.io) {
        subscribedStreams.add(stream)
        val cursor = cursors[stream] ?: 0L
        backfillStream(stream, cursor)
        activeSocket?.send("""{"type":"subscribe","streams":["$stream"]}""")
    }

    suspend fun unsubscribe(stream: String) = withContext(dispatchers.io) {
        subscribedStreams.remove(stream)
        activeSocket?.send("""{"type":"unsubscribe","streams":["$stream"]}""")
    }

    private suspend fun openSocketAndWait(wsUrl: String, bearer: String): Boolean {
        val closedSignal = kotlinx.coroutines.CompletableDeferred<Boolean>()
        var opened = false
        val request = Request.Builder()
            .url(wsUrl)
            .header("Authorization", bearer)
            .build()

        val socket = wsClient.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                opened = true
                lastPongMs = System.currentTimeMillis()
                _connectionState.value = RealtimeConnectionState.Connected
                if (subscribedStreams.isNotEmpty()) {
                    val listJson = subscribedStreams.joinToString(",") { "\"$it\"" }
                    webSocket.send("""{"type":"subscribe","streams":[$listJson]}""")
                    scope.launch {
                        subscribedStreams.toList().forEach { s ->
                            backfillStream(s, cursors[s] ?: 0L)
                        }
                    }
                }
                startHeartbeatWatchdog(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val obj = runCatching { json.parseToJsonElement(text).jsonObject }.getOrNull()
                    ?: return
                when (obj["type"]?.jsonPrimitive?.content) {
                    "pong" -> lastPongMs = System.currentTimeMillis()
                    "hint" -> {
                        val stream = obj["stream"]?.jsonPrimitive?.content ?: return
                        val seq = obj["seq"]?.jsonPrimitive?.longOrNull ?: return
                        val eventId = obj["event_id"]?.jsonPrimitive?.content ?: return
                        val kind = obj["kind"]?.jsonPrimitive?.content ?: return
                        val prev = cursors[stream] ?: 0L
                        if (seq > prev + 1) {
                            scope.launch { backfillStream(stream, prev) }
                        } else if (seq > prev) {
                            cursors[stream] = seq
                        }
                        _hints.tryEmit(WsHintEvent(stream, seq, eventId, kind))
                    }
                }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
                if (code == 4401 || code == 4403) {
                    subscribedStreams.clear()
                }
                closedSignal.complete(opened)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                closedSignal.complete(opened)
            }
        })
        activeSocket = socket
        val result = closedSignal.await()
        pongJob?.cancel()
        activeSocket = null
        _connectionState.value = RealtimeConnectionState.Disconnected
        return result
    }

    private fun startHeartbeatWatchdog(webSocket: WebSocket) {
        pongJob?.cancel()
        pongJob = scope.launch {
            while (isActive && activeSocket === webSocket) {
                delay(25_000)
                if (activeSocket !== webSocket) break
                val sentAt = System.currentTimeMillis()
                webSocket.send("""{"type":"ping"}""")
                delay(10_000)
                if (lastPongMs < sentAt) {
                    webSocket.close(1001, "pong timeout")
                    break
                }
            }
        }
    }

    private suspend fun backfillStream(stream: String, cursor: Long) {
        val outcome = sessions.withAuthenticatedCall { bearer ->
            syncApi.sync(bearer, stream, cursor)
        }
        if (outcome is Outcome.Received) {
            val dto = outcome.value
            cursors[stream] = dto.nextCursor
            if (dto.snapshotRequired) {
                _connectionState.value = RealtimeConnectionState.SnapshotRequired
            }
        }
    }

    private fun disconnectSocket() {
        pongJob?.cancel()
        pongJob = null
        activeSocket?.close(1000, "lifecycle")
        activeSocket = null
        _connectionState.value = RealtimeConnectionState.Disconnected
    }

    private fun backoffMillis(attempt: Int): Long {
        val baseSeconds = min(60L, 1L shl min(attempt, 6))
        val jitterMs = Random.nextLong(0, 1000)
        return baseSeconds * 1000L + jitterMs
    }
}
