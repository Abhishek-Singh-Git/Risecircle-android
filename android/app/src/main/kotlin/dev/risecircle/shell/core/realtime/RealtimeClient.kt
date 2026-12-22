package dev.risecircle.shell.core.realtime

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.appOrigin
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArraySet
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
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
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

internal val eventsUrl = appOrigin.toString().replaceFirst("https://", "wss://") + "v1/events"

internal fun eventRequest(wsUrl: String, token: String): Request {
    require(wsUrl == eventsUrl)
    return Request.Builder().url(wsUrl).header("Authorization", "Bearer $token").build()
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
        .followRedirects(false)
        .followSslRedirects(false)
        .pingInterval(25, TimeUnit.SECONDS)
        .readTimeout(35, TimeUnit.SECONDS)
        .build()

    private val _connectionState =
        MutableStateFlow<RealtimeConnectionState>(RealtimeConnectionState.Disconnected)
    val connectionState: StateFlow<RealtimeConnectionState> = _connectionState.asStateFlow()

    private val _hints = MutableSharedFlow<WsHintEvent>(extraBufferCapacity = 64)
    val hints: SharedFlow<WsHintEvent> = _hints.asSharedFlow()

    private val closeEpoch = MutableStateFlow(0L)
    internal val accessLoss = closeEpoch.asStateFlow()
    private val repair = Mutex()
    private val subscribedStreams = CopyOnWriteArraySet<String>()
    private val hasSubscriptions = MutableStateFlow(false)
    private val cursors = ConcurrentHashMap<String, Long>()
    @Volatile private var activeSocket: WebSocket? = null
    private var runnerJob: Job? = null
    private var pongJob: Job? = null
    @Volatile private var lastPongMs: Long = 0L

    @Synchronized
    fun startForeground(wsUrl: String = eventsUrl) {
        require(wsUrl == eventsUrl)
        if (runnerJob?.isActive == true) return
        runnerJob = scope.launch {
            var attempt = 0
            while (isActive) {
                hasSubscriptions.first { it }
                if (sessions.state.value !is SessionState.Authenticated) break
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

    @Synchronized
    fun stopForeground() {
        runnerJob?.cancel()
        runnerJob = null
        disconnectSocket()
    }

    internal fun isSubscribed(stream: String) = stream in subscribedStreams

    @Synchronized
    internal fun clearSession() {
        stopForeground()
        subscribedStreams.clear()
        hasSubscriptions.value = false
        cursors.clear()
    }

    suspend fun subscribe(stream: String) = withContext(dispatchers.io) {
        subscribedStreams.add(stream)
        hasSubscriptions.value = true
        val cursor = cursors[stream] ?: 0L
        backfillStream(stream, cursor)
        activeSocket?.send("""{"type":"subscribe","streams":["$stream"]}""")
    }

    suspend fun unsubscribe(stream: String) = withContext(dispatchers.io) {
        subscribedStreams.remove(stream)
        cursors.remove(stream)
        hasSubscriptions.value = subscribedStreams.isNotEmpty()
        val sent = activeSocket?.send("""{"type":"unsubscribe","streams":["$stream"]}""")
        if (subscribedStreams.isEmpty()) activeSocket?.close(1000, "unsubscribed")
        sent
    }

    private suspend fun openSocketAndWait(wsUrl: String, bearer: String): Boolean {
        val closedSignal = kotlinx.coroutines.CompletableDeferred<Boolean>()
        var opened = false
        val request = eventRequest(wsUrl, bearer)
        val owner = kotlin.coroutines.coroutineContext[Job] ?: error("Missing socket owner")

        val socket = wsClient.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (!owner.isActive) {
                    webSocket.cancel()
                    return
                }
                opened = true
                lastPongMs = System.currentTimeMillis()
                _connectionState.value = RealtimeConnectionState.Connected
                if (subscribedStreams.isNotEmpty()) {
                    val listJson = subscribedStreams.joinToString(",") { "\"$it\"" }
                    webSocket.send("""{"type":"subscribe","streams":[$listJson]}""")
                    scope.launch(owner) {
                        subscribedStreams.toList().forEach { s ->
                            backfillStream(s, cursors[s] ?: 0L)
                        }
                    }
                }
                startHeartbeatWatchdog(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (!owner.isActive) return
                val obj = runCatching { json.parseToJsonElement(text).jsonObject }.getOrNull()
                    ?: return
                when (obj["type"]?.jsonPrimitive?.content) {
                    "pong" -> lastPongMs = System.currentTimeMillis()
                    "subscribed" -> {
                        val stream = obj["stream"]?.jsonPrimitive?.content ?: return
                        val head = obj["head_seq"]?.jsonPrimitive?.longOrNull ?: return
                        val cursor = cursors[stream] ?: 0L
                        if (isSubscribed(stream) && head > cursor) {
                            scope.launch(owner) { backfillStream(stream, cursor) }
                        }
                    }
                    "hint" -> {
                        val stream = obj["stream"]?.jsonPrimitive?.content ?: return
                        if (!isSubscribed(stream)) return
                        val seq = obj["seq"]?.jsonPrimitive?.longOrNull ?: return
                        val eventId = obj["event_id"]?.jsonPrimitive?.content ?: return
                        val kind = obj["kind"]?.jsonPrimitive?.content ?: return
                        val prev = cursors[stream] ?: 0L
                        if (seq <= prev) return
                        if (seq > prev + 1) {
                            scope.launch(owner) { backfillStream(stream, prev) }
                        } else if (seq > prev) {
                            cursors[stream] = seq
                        }
                        if (!_hints.tryEmit(WsHintEvent(stream, seq, eventId, kind))) {
                            _connectionState.value = RealtimeConnectionState.SnapshotRequired
                        }
                    }
                }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
                if (owner.isActive && (code == 4401 || code == 4403)) {
                    denySocket()
                }
                closedSignal.complete(opened)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (owner.isActive && (response?.code == 401 || response?.code == 403)) denySocket()
                closedSignal.complete(opened)
            }
        })
        synchronized(this) {
            if (!owner.isActive) {
                socket.cancel()
                return false
            }
            activeSocket = socket
        }
        try {
            return closedSignal.await()
        } finally {
            socket.cancel()
            synchronized(this) {
                if (activeSocket === socket) disconnectSocket()
            }
        }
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

    private fun denySocket() {
        subscribedStreams.clear()
        hasSubscriptions.value = false
        cursors.clear()
        closeEpoch.update { it + 1 }
    }

    // Feed only change identifiers to consumers. They reload from authorized REST projections.
    private suspend fun backfillStream(stream: String, cursor: Long) = repair.withLock {
        var next = maxOf(cursor, cursors[stream] ?: 0L)
        // Bound a hot stream. Chat also reloads its authoritative projection on snapshot.
        var pages = 0
        while (stream in subscribedStreams) {
            if (++pages > 10) {
                _connectionState.value = RealtimeConnectionState.SnapshotRequired
                break
            }
            val outcome = sessions.withAuthenticatedCall { token ->
                syncApi.sync("Bearer $token", stream, next)
            }
            if (outcome !is Outcome.Received || stream !in subscribedStreams) break
            val page = outcome.value
            if (page.stream != stream) break
            if (page.snapshotRequired) {
                cursors.merge(stream, page.nextCursor) { old, new -> maxOf(old, new) }
                _connectionState.value = RealtimeConnectionState.SnapshotRequired
                break
            }
            if (page.nextCursor <= next || page.nextCursor > page.headSeq) break
            for (change in page.changes) {
                if (change.seq > next && stream in subscribedStreams) {
                    _hints.emit(WsHintEvent(stream, change.seq, change.eventId, change.kind))
                }
            }
            next = page.nextCursor
            cursors.merge(stream, next) { old, new -> maxOf(old, new) }
            if (next >= page.headSeq) break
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
