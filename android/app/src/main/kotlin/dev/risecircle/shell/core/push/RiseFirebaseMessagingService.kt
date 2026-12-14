package dev.risecircle.shell.core.push

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class RiseFirebaseMessagingService : FirebaseMessagingService() {

    override fun onNewToken(token: String) {
        super.onNewToken(token)
        PushSyncWorker.enqueueTokenBind(applicationContext, token)
    }

    override fun onMessageReceived(message: RemoteMessage) {
        super.onMessageReceived(message)
        val eventId = message.data["event_id"]
        val category = message.data["category"]
        PushSyncWorker.enqueueReconcile(applicationContext, eventId, category)
    }

    override fun onDeletedMessages() {
        super.onDeletedMessages()
        PushSyncWorker.enqueueReconcile(applicationContext, eventId = null, category = null)
    }
}
