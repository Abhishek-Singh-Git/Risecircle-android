package dev.risecircle.shell

import android.app.Application
import android.os.Bundle
import android.os.StrictMode
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import dev.risecircle.shell.core.ui.RiseTheme
import dagger.hilt.android.AndroidEntryPoint
import dagger.hilt.android.HiltAndroidApp
import dev.risecircle.shell.core.navigation.AppGraph
import java.util.concurrent.atomic.AtomicInteger
import javax.inject.Inject

@HiltAndroidApp
class ShellApplication : Application()

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    @Inject lateinit var graph: AppGraph
    val mainThreadViolations = AtomicInteger()
    private var previousPolicy: StrictMode.ThreadPolicy? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            RiseTheme { graph.Root() }
        }
    }

    override fun onResume() {
        super.onResume()
        previousPolicy = StrictMode.getThreadPolicy()
        val counter = mainThreadViolations
        StrictMode.setThreadPolicy(
            StrictMode.ThreadPolicy.Builder()
                .detectDiskReads().detectDiskWrites().detectNetwork()
                .penaltyListener(mainExecutor) { counter.incrementAndGet() }
                .build()
        )
    }

    override fun onPause() {
        previousPolicy?.let { StrictMode.setThreadPolicy(it) }
        previousPolicy = null
        super.onPause()
    }
}
