package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class IdentityTest {
    @Test fun privateColdLinkNeverStartsAGuestSnapshot(){
        val b=Bites()
        b.link(Target(Route.Mine))
        b.guest()
        assertEquals(Gate.Login,b.gate)
        assertEquals(Route.Mine,b.pending?.route)
        assertFalse(b.busy)
        b.cancel()
        assertEquals(Gate.Welcome,b.gate)
        assertNull(b.pending)
    }
    @Test fun authReturnTargetMustSurviveOfflineBootstrap(){
        val b=Bites()
        b.gate=Gate.App
        b.pending=Target(Route.Detail,id="00000000-0000-4000-8000-000000000003")
        b.guest()
        assertTrue(b.busy)
        assertEquals(Route.Detail,b.pending?.route)
        b.logout()
        assertNull(b.pending)
    }
}
