package dev.risecircle.shell.core.push

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build

object NotificationChannels {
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
        val title = category.replaceFirstChar { it.uppercase() }
        val notification = Notification.Builder(context, CHANNEL_VERIFIED_UPDATES)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(summary)
            .setAutoCancel(true)
            .build()
        nm.notify(eventId.hashCode(), notification)
    }
}
