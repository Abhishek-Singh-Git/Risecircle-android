package dev.risecircle.shell

import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.storage.DisplayPreferences
import dev.risecircle.shell.core.sync.PendingQueue

@EntryPoint
@InstallIn(SingletonComponent::class)
interface StorageEntry {
    fun queue(): PendingQueue
    fun preferences(): DisplayPreferences
    fun dispatchers(): AppDispatchers
}
