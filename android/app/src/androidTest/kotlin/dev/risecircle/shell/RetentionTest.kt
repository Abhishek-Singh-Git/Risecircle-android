package dev.risecircle.shell

import android.os.SystemClock
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.lang.ref.WeakReference
import leakcanary.AppWatcher
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class RetentionTest {
    @Test fun destroyedActivityIsReleased() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            lateinit var old: WeakReference<MainActivity>
            scenario.onActivity { old = WeakReference(it) }
            scenario.recreate()
            instrumentation.waitForIdleSync()
            val deadline = SystemClock.elapsedRealtime() + 10_000
            while (old.get() != null && SystemClock.elapsedRealtime() < deadline) {
                Runtime.getRuntime().gc()
                System.runFinalization()
                SystemClock.sleep(200)
            }
            assertNull("Destroyed activity retained", old.get())
            assertEquals("LeakCanary retained objects", 0, AppWatcher.objectWatcher.retainedObjectCount)
        }
    }
}
