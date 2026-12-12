package dev.risecircle.shell.core.navigation

import androidx.compose.runtime.Composable
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import dagger.Binds
import dagger.Module
import dagger.hilt.InstallIn
import dagger.hilt.android.components.ActivityComponent
import dev.risecircle.shell.core.ui.DeviceDetails
import dev.risecircle.shell.core.ui.LabRoute
import dev.risecircle.shell.core.ui.LabViewModel
import javax.inject.Inject
import kotlinx.serialization.Serializable

interface AppGraph {
    @Composable fun Root()
}

@Serializable internal data object Lab
@Serializable internal data object Details

class DiagnosticGraph @Inject constructor() : AppGraph {
    @Composable
    override fun Root() {
        val controller = rememberNavController()
        NavHost(controller, startDestination = Lab) {
            composable<Lab> { entry ->
                LabRoute(hiltViewModel<LabViewModel>(entry)) {
                    controller.navigate(Details) { launchSingleTop = true }
                }
            }
            composable<Details> {
                DeviceDetails { controller.popBackStack() }
            }
        }
    }
}

@Module
@InstallIn(ActivityComponent::class)
abstract class NavigationModule {
    @Binds abstract fun graph(implementation: DiagnosticGraph): AppGraph
}
