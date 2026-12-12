package dev.risecircle.shell

import androidx.lifecycle.SavedStateHandle
import app.cash.turbine.test
import dev.risecircle.shell.core.concurrency.AppDispatchers
import dev.risecircle.shell.core.concurrency.Clock
import dev.risecircle.shell.core.ui.CheckState
import dev.risecircle.shell.core.ui.LabAction
import dev.risecircle.shell.core.ui.LabViewModel
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class LabViewModelTest {
    private val schedulerDispatcher = StandardTestDispatcher()
    private val threads = object : AppDispatchers {
        override val main = schedulerDispatcher
        override val default = StandardTestDispatcher(main.scheduler)
        override val io = StandardTestDispatcher(main.scheduler)
    }

    @Before fun installMain() = Dispatchers.setMain(threads.main)
    @After fun resetMain() = Dispatchers.resetMain()

    @Test fun onlyOneStartPerKey() = runTest {
        var reads = 0
        val vm = LabViewModel(SavedStateHandle(), Clock { reads++; Instant.EPOCH }, threads)
        vm.state.test {
            assertEquals(CheckState.Loading, awaitItem().check)
            repeat(4) { vm.startOnce(0) }
            assertEquals(1, awaitItem().starts)
            advanceUntilIdle()
            assertEquals(CheckState.Ready(Instant.EPOCH), awaitItem().check)
            vm.startOnce(0)
            expectNoEvents()
            assertEquals(1, reads)
        }
    }

    @Test fun errorIsRedactedAndRetryGetsNewKey() = runTest {
        var attempts = 0
        val vm = LabViewModel(SavedStateHandle(), Clock {
            if (++attempts == 1) error("do not expose")
            Instant.EPOCH
        }, threads)
        vm.startOnce(0)
        advanceUntilIdle()
        assertSame(CheckState.Error, vm.state.value.check)
        vm.accept(LabAction.Retry)
        assertSame(CheckState.Loading, vm.state.value.check)
        vm.startOnce(0)
        vm.startOnce(1)
        advanceUntilIdle()
        assertEquals(2, attempts)
        assertEquals(CheckState.Ready(Instant.EPOCH), vm.state.value.check)
    }

    @Test fun supersededWorkCannotPublish() = runTest {
        var reads = 0
        val vm = LabViewModel(SavedStateHandle(), Clock { reads++; Instant.EPOCH }, threads)
        vm.startOnce(0)
        vm.accept(LabAction.Retry)
        vm.startOnce(1)
        advanceUntilIdle()
        assertEquals(1, reads)
        assertEquals(2, vm.state.value.starts)
        assertEquals(1, vm.state.value.key)
    }

    @Test fun newOwnerRestoresOnlyBoundedDraft() = runTest {
        val handle = SavedStateHandle()
        val clock = Clock { Instant.EPOCH }
        val vm = LabViewModel(handle, clock, threads)
        vm.accept(LabAction.Edit("a".repeat(200)))
        vm.startOnce(0)
        advanceUntilIdle()
        assertEquals(setOf("diagnostic_draft"), handle.keys())
        val next = LabViewModel(SavedStateHandle(handle.keys().associateWith { handle.get<String>(it) }), clock, threads)
        assertEquals("a".repeat(120), next.state.value.draft)
        assertSame(CheckState.Loading, next.state.value.check)
        assertEquals(0, next.state.value.starts)
    }
}
