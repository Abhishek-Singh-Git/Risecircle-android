package dev.risecircle.shell.core.realtime

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.network.Outcome
import dev.risecircle.shell.core.network.appOrigin
import dev.risecircle.shell.core.network.localApiTrust
import dev.risecircle.shell.core.session.SessionManager
import dev.risecircle.shell.core.session.SessionState
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.math.min
import kotlin.random.Random
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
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
import kotlinx.serialization.json.JsonPrimitive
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
        .localApiTrust(appOrigin)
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
    // A fresh identity on rejoin prevents a late page from updating a new subscription.
    private class Subscription { var cursor = 0L }
    private val subscriptions = ConcurrentHashMap<String, Subscription>()
    private val hasSubscriptions = MutableStateFlow(false)
    private val snapshotEpoch = MutableStateFlow(0L)
    internal val snapshots = snapshotEpoch.asStateFlow()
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

    internal fun isSubscribed(stream: String) = subscriptions.containsKey(stream)

    @Synchronized
    internal fun clearSession() {
        stopForeground()
        subscriptions.clear()
        hasSubscriptions.value = false
    }

    suspend fun subscribe(stream: String) = withContext(dispatchers.io) {
        val subscription = synchronized(this@RealtimeClient) {
            val current = subscriptions.getOrPut(stream) { Subscription() }
            hasSubscriptions.value = true
            activeSocket?.send("""{"type":"subscribe","streams":["$stream"]}""")
            current
        }
        reconcile(stream, subscription)
    }

    suspend fun unsubscribe(stream: String) = withContext(dispatchers.io) {
        synchronized(this@RealtimeClient) {
            subscriptions.remove(stream)
            hasSubscriptions.value = subscriptions.isNotEmpty()
            val sent = activeSocket?.send("""{"type":"unsubscribe","streams":["$stream"]}""")
            if (subscriptions.isEmpty()) activeSocket?.close(1000, "unsubscribed")
            sent
        }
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
                val joined = subscriptions.toMap()
                if (joined.isNotEmpty()) {
                    val listJson = joined.keys.joinToString(",") { "\"$it\"" }
                    webSocket.send("""{"type":"subscribe","streams":[$listJson]}""")
                    scope.launch(owner) {
                        joined.forEach { (stream, subscription) ->
                            reconcile(stream, subscription)
                        }
                    }
                }
                startHeartbeatWatchdog(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (!owner.isActive) return
                val obj = runCatching { json.parseToJsonElement(text).jsonObject }.getOrNull()
                    ?: return
                when ((obj["type"] as? JsonPrimitive)?.content) {
                    "pong" -> lastPongMs = System.currentTimeMillis()
                    "subscribed" -> {
                        val stream = (obj["stream"] as? JsonPrimitive)?.content ?: return
                        val head = (obj["head_seq"] as? JsonPrimitive)?.longOrNull ?: return
                        val current = subscriptions[stream] ?: return
                        scope.launch(owner) { reconcile(stream, current, head = head) }
                    }
                    "hint" -> {
                        val stream = (obj["stream"] as? JsonPrimitive)?.content ?: return
                        val seq = (obj["seq"] as? JsonPrimitive)?.longOrNull ?: return
                        val eventId = (obj["event_id"] as? JsonPrimitive)?.content ?: return
                        val kind = (obj["kind"] as? JsonPrimitive)?.content ?: return
                        val hint = WsHintEvent(stream, seq, eventId, kind)
                        scope.launch(owner, start = CoroutineStart.UNDISPATCHED) { receiveHint(hint) }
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

    @Synchronized
    private fun denySocket() {
        subscriptions.clear()
        hasSubscriptions.value = false
        activeSocket?.cancel()
        closeEpoch.update { it + 1 }
    }

    private fun requireSnapshot() {
        _connectionState.value = RealtimeConnectionState.SnapshotRequired
        snapshotEpoch.update { it + 1 }
    }

    internal suspend fun receiveHint(hint: WsHintEvent) {
        val current = subscriptions[hint.stream] ?: return
        reconcile(hint.stream, current, hint)
    }

    // Serialize pushes and REST repairs. Never publish the gap-triggering hint speculatively.
    private suspend fun reconcile(
        stream: String,
        current: Subscription,
        hint: WsHintEvent? = null,
        head: Long? = null
    ): Unit = repair.withLock {
        if (subscriptions[stream] !== current) return@withLock
        val target = hint?.seq ?: head
        if (target != null && target <= current.cursor) return@withLock
        if (hint != null && hint.seq == current.cursor + 1) {
            publish(current, hint)
            return@withLock
        }

        repeat(10) {
            val next = current.cursor
            val outcome = sessions.withAuthenticatedCall { token ->
                syncApi.sync("Bearer $token", stream, next)
            }
            if (subscriptions[stream] !== current) return@withLock
            if (outcome is Outcome.Denied && outcome.status in setOf(401, 403, 404)) {
                synchronized(this@RealtimeClient) {
                    if (subscriptions[stream] === current) denySocket()
                }
                return@withLock
            }
            val page = (outcome as? Outcome.Received)?.value
            if (page == null || page.stream != stream || page.nextCursor !in next..page.headSeq) {
                requireSnapshot()
                return@withLock
            }
            if (page.snapshotRequired) {
                current.cursor = page.nextCursor
                requireSnapshot()
                return@withLock
            }
            if (page.nextCursor == next) {
                if (page.headSeq > next || (target != null && target > next) || page.changes.isNotEmpty()) {
                    requireSnapshot()
                }
                return@withLock
            }
            var previous = next
            var skipped = false
            for (change in page.changes) {
                if (change.seq <= previous || change.seq > page.nextCursor) {
                    requireSnapshot()
                    return@withLock
                }
                if (change.seq != previous + 1) skipped = true
                previous = change.seq
            }
            // A filtered page can advance the cursor without carrying every change.
            // Invalidate the projection instead of offering an incomplete sequence.
            if (skipped || previous != page.nextCursor) {
                requireSnapshot()
            } else {
                for (change in page.changes) {
                    if (subscriptions[stream] !== current) return@withLock
                    publish(current, WsHintEvent(stream, change.seq, change.eventId, change.kind))
                }
            }
            current.cursor = page.nextCursor
            if (current.cursor >= page.headSeq) {
                if (target != null && current.cursor < target) requireSnapshot()
                return@withLock
            }
        }
        requireSnapshot()
    }

    private fun publish(current: Subscription, hint: WsHintEvent) {
        if (subscriptions[hint.stream] !== current) return
        current.cursor = hint.seq
        if (!_hints.tryEmit(hint)) requireSnapshot()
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
