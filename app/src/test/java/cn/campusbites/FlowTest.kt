package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class FlowTest {
    @Test fun everyPrivateTargetIsGuarded() {
        for (r in Route.entries) {
            if(r in listOf(Route.Home,Route.Discover,Route.Ai,Route.Detail,Route.Compare,Route.PlaceReviews,Route.OfferReviews)) assertFalse(r.locked)
            else assertTrue(r.name,r.locked)
            assertEquals(r,routeOf(r.link))
        }
        assertNull(routeOf("arbitrary"))
        assertEquals(listOf(Route.Home,Route.Discover,Route.Ai,Route.Records,Route.Mine),tabs)
    }
    @Test fun explicitOverrideSurvivesProfileAndUndo() {
        val f=MealScope(campus="A",day="2026-12-21",period="p",budget=12,light=true,
            exclude=setOf("x"),skipped=listOf("o"),place="v")
        val s=f.request()
        assertEquals(12,s.i("budget"))
        assertEquals("v",s.s("place"))
        assertEquals(listOf("o"),s.strings("skipped"))
        assertEquals(listOf("x"),s.strings("exclude"))
        assertTrue(s.optBoolean("light"))
        assertFalse(f.copy(budget=null).request().has("budget"))
        assertEquals(15,f.copy(budget=15).request().i("budget"))
    }
    @Test fun mealBoundaryDiscardsOnlyTemporaryContext(){
        val f=MealScope("A","d","p",light=true,budget=12,skipped=listOf("a"),seen=setOf("b"),exclude=setOf("x"))
        assertEquals(f,f.enter("A","d","p"))
        assertEquals(MealScope("A","d","q",budget=12,light=true,exclude=setOf("x")),f.enter("A","d","q"))
        assertEquals(MealScope("A","e","p",exclude=setOf("x")),f.enter("A","e","p"))
    }
    @Test fun versionPinsRejectMixedPagesAndMalformedData(){
        val pins=obj("catalog_version" to 1,"media_version" to 1,"config_version" to 1,"schema_version" to 2)
        checkPins(pins,pins)
        assertThrows(CloudError::class.java){checkPins(pins,J(pins.toString()).put("media_version",2))}
        assertThrows(CloudError::class.java){checkPins(J(),J())}
        assertThrows(CloudError::class.java){checkOffer(obj("name" to "x"),MealScope(),true)}
    }
}
