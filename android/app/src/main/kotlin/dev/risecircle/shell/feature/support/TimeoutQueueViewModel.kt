package dev.risecircle.shell.feature.support

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Isolated S40 state holder that displays waiting queue entries separately
 * from active leases, cancellations, and expiry reasons. Never renders a queued item as a block.
 */
sealed interface TimeoutQueueItemState {
    data class Active(val leaseId: String, val appPackage: String, val expiresAt: String) :
        TimeoutQueueItemState

    data class Waiting(
        val queueId: String,
        val appPackage: String,
        val position: Int,
        val expiresAt: String
    ) : TimeoutQueueItemState

    data class Ended(val id: String, val appPackage: String, val reason: String) :
        TimeoutQueueItemState
}

class TimeoutQueueViewModel {
    private val _items = MutableStateFlow<List<TimeoutQueueItemState>>(emptyList())
    val items: StateFlow<List<TimeoutQueueItemState>> = _items.asStateFlow()

    fun setItems(items: List<TimeoutQueueItemState>) {
        _items.value = items
    }
}
