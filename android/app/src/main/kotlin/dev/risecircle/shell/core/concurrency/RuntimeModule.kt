package dev.risecircle.shell.core.concurrency

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import java.time.Instant
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers

fun interface Clock {
    fun now(): Instant
}

interface AppDispatchers {
    val main: CoroutineDispatcher
    val io: CoroutineDispatcher
    val default: CoroutineDispatcher
}

@Module
@InstallIn(SingletonComponent::class)
object RuntimeModule {
    @Provides fun clock(): Clock = Clock { Instant.now() }

    @Provides fun dispatchers(): AppDispatchers = object : AppDispatchers {
        override val main = Dispatchers.Main.immediate
        override val io = Dispatchers.IO
        override val default = Dispatchers.Default
    }
}
