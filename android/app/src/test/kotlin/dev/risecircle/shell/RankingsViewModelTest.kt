package dev.risecircle.shell

import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.feature.rankings.describeRankMovement
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import org.junit.Assert.assertEquals
import org.junit.Test

class RankingsViewModelTest {
    private val testDispatchers = object : AppDispatchers {
        override val main: CoroutineDispatcher = Dispatchers.Unconfined
        override val io: CoroutineDispatcher = Dispatchers.Unconfined
        override val default: CoroutineDispatcher = Dispatchers.Unconfined
    }

    @Test
    fun rankMovementUsesPlainWords() {
        assertEquals("New entry", describeRankMovement(1, null))
        assertEquals("Up 2", describeRankMovement(1, 3))
        assertEquals("Down 1", describeRankMovement(3, 2))
        assertEquals("Unchanged", describeRankMovement(2, 2))
        assertEquals(Dispatchers.Unconfined, testDispatchers.io)
    }
}
