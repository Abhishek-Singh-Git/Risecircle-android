package dev.risecircle.shell.core.push

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import dev.risecircle.shell.MainActivity

object NotificationChannels {
    internal const val OPEN_INBOX = "dev.risecircle.shell.OPEN_INBOX"
    const val CHANNEL_VERIFIED_UPDATES = "verified_updates"

    fun ensureChannels(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        if (nm.getNotificationChannel(CHANNEL_VERIFIED_UPDATES) == null) {
            val channel = NotificationChannel(
                CHANNEL_VERIFIED_UPDATES,
                "Circle Updates",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Verified updates from your circles"
            }
            nm.createNotificationChannel(channel)
        }
    }

    internal fun dismiss(context: Context, itemId: String) {
        context.getSystemService(NotificationManager::class.java)?.cancel(itemId, 0)
    }

    fun showVerifiedUpdate(
        context: Context,
        eventId: String,
        category: String,
        summary: String
    ) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        if (!nm.areNotificationsEnabled()) {
            return
        }
        ensureChannels(context)
        val itemId = inboxId(eventId) ?: return
        val tap = Intent(context, MainActivity::class.java).apply {
            action = OPEN_INBOX
            identifier = itemId
            flags = Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        val content = PendingIntent.getActivity(context, 0, tap, PendingIntent.FLAG_IMMUTABLE)
        val publicVersion = Notification.Builder(context, CHANNEL_VERIFIED_UPDATES)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("RiseCircle")
            .setContentText("You have an update.")
            .build()
        val title = category.replaceFirstChar { it.uppercase() }
        val notification = Notification.Builder(context, CHANNEL_VERIFIED_UPDATES)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(summary)
            .setContentIntent(content)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(publicVersion)
            .setOnlyAlertOnce(true)
            .setAutoCancel(true)
            .build()
        nm.notify(itemId, 0, notification)
    }
}
