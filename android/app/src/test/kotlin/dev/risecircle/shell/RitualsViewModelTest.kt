package dev.risecircle.shell

import dev.risecircle.shell.feature.rituals.formatRitualWindow
import java.time.ZoneId
import org.junit.Assert.assertTrue
import org.junit.Test

class RitualsViewModelTest {
    @Test
    fun formatRitualWindowShowsBothZonesForSameUtcInstant() {
        val label = formatRitualWindow(
            startsAtUtc = "2026-10-05T13:00:00Z",
            organizerZone = "America/New_York",
            localZone = ZoneId.of("Asia/Kolkata")
        )
        assertTrue(label.contains("18:30 (Asia/Kolkata)"))
        assertTrue(label.contains("09:00 (America/New_York)"))
    }
}
