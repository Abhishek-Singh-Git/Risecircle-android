package dev.risecircle.shell.core.push

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import dev.risecircle.shell.core.network.Outcome
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

internal data class InboxUi(
    val result: Outcome<InboxResponse>? = null,
    val marking: String? = null,
    val warning: String? = null
)

internal data class PreferencesUi(
    val result: Outcome<PreferencesResponse>? = null,
    val edits: List<NotificationPrefItem>? = null,
    val saving: Boolean = false,
    val warning: String? = null,
    val saved: Boolean = false
)

@HiltViewModel
internal class InboxViewModel @Inject constructor(private val actions: InboxActions) : ViewModel() {
    private val inbox = MutableStateFlow(InboxUi())
    val ui = inbox.asStateFlow()
    private val preferences = MutableStateFlow(PreferencesUi())
    val prefs = preferences.asStateFlow()
    private var reading: Job? = null

    fun refresh() {
        if (inbox.value.marking != null) return
        reading?.cancel()
        inbox.value = InboxUi()
        reading = viewModelScope.launch { inbox.value = InboxUi(actions.list()) }
    }

    fun markRead(id: String) {
        val page = inbox.value
        val data = (page.result as? Outcome.Received)?.value ?: return
        if (page.marking != null || data.currentItems().none { it.id == id && it.readAt == null }) return
        inbox.value = page.copy(marking = id, warning = null)
        viewModelScope.launch {
            // Only a server read supplies a read timestamp. Never infer one from the tap.
            inbox.value = when (val outcome = actions.markRead(id)) {
                is Outcome.Received -> InboxUi(actions.list())
                is Outcome.Denied -> InboxUi(outcome)
                else -> page.copy(warning = "Read status unconfirmed. Refresh to check.")
            }
        }
    }

    fun loadPreferences() {
        if (preferences.value.saving || preferences.value.edits != null) return
        reading?.cancel()
        preferences.value = PreferencesUi()
        reading = viewModelScope.launch { preferences.value = PreferencesUi(actions.preferences()) }
    }

    fun change(item: NotificationPrefItem) {
        val state = preferences.value
        val original = (state.result as? Outcome.Received)?.value?.items ?: return
        if (state.saving) return
        val next = (state.edits ?: original).map { if (it.category == item.category) item else it }
        preferences.value = state.copy(edits = next.takeUnless { it == original }, warning = null, saved = false)
    }

    fun save() {
        val state = preferences.value
        val edits = state.edits ?: return
        if (state.saving) return
        preferences.value = state.copy(saving = true, warning = null)
        viewModelScope.launch {
            preferences.value = when (val outcome = actions.updatePreferences(edits)) {
                is Outcome.Received -> PreferencesUi(outcome, saved = true)
                is Outcome.Denied -> PreferencesUi(outcome)
                else -> state.copy(warning = "Save unconfirmed. Your choices are still here.")
            }
        }
    }
}
