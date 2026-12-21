package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class JourneyStateTest {
    private val dish="00000000-0000-4000-8000-000000000001"
    @Test fun guardRetainsSourceAndDoesNotFetch(){
        val b=Bites()
        b.gate=Gate.App
        b.f=MealScope("site","d","p",12,exclude=setOf("x"))
        b.stack=listOf(Target(Route.Discover),Target(Route.Detail,id=dish))
        b.discovery.term="rice"
        val position=b.scroll()
        for(r in Route.entries.filter{it.locked}){
            b.open(Target(r,id=dish))
            assertEquals(Gate.Login,b.gate)
            assertEquals(dish,b.pending?.id)
            assertFalse(b.busy)
            b.cancel()
            assertEquals(Route.Detail,b.route)
            assertSame(position,b.scroll())
            assertEquals("rice",b.discovery.term)
            assertEquals(12,b.f.budget)
        }
    }
    @Test fun exitResetsNestedScreenAndLateTargets(){
        val b=Bites()
        b.gate=Gate.App
        b.f=MealScope("x","a","lunch",20)
        b.stack=listOf(Target(Route.Mine),Target(Route.Feedback))
        b.me=obj("uid" to "other","favorites" to listOf(dish))
        b.chosen=obj("id" to dish)
        b.pending=Target(Route.Profile)
        b.discovery.term="last"
        b.uncertain=Write("profile",obj("base" to 0),"saved",null)
        b.logout()
        assertEquals(Gate.Welcome,b.gate)
        assertFalse(b.member)
        assertEquals(1,b.stack.size)
        assertEquals(Route.Home,b.route)
        assertEquals(MealScope(),b.f)
        assertNull(b.chosen)
        assertNull(b.uncertain)
        assertNull(b.pending)
        assertEquals("",b.discovery.term)
    }
    @Test fun priceAndMediaDoNotInventFacts(){
        val row=obj("priceCents" to null,"id" to dish,"name" to "item","place" to "home","campus" to "a",
            "kind" to "k","status" to "pending","source" to "fixture","revision" to 1,
            "media" to obj("url" to "/v2/media/not-this-offer/1/a"))
        checkOffer(row,MealScope(campus="a"),false)
        assertTrue(row.isNull("media"))
        assertEquals("待核价",row.money())
        assertEquals("¥0",row.put("priceCents",0).money())
        assertEquals("¥15.09",row.put("priceCents",1509).money())
        assertThrows(CloudError::class.java){checkOffer(row,MealScope(campus="a"),true)}
    }
    @Test fun changeOfCampusCannotKeepOldWindow(){
        val f=MealScope("A","d","p",15,"c",true,true,exclude=setOf("x"),skipped=listOf(dish),seen=setOf(dish))
        val next=f.enter("B","d","p")
        assertNull(next.place)
        assertTrue(next.light && next.strict)
        assertEquals(15,next.budget)
        assertEquals(f.exclude,next.exclude)
        assertTrue(next.seen.isEmpty() && next.skipped.isEmpty())
    }

    @Test fun screenExpiresWithServerNotDeviceClock(){
        val now=1_800_000_000L
        val cfg=obj("server_time" to now,"slots" to obj(),"utcOffset" to 480)
        assertEquals(28L,refreshAfter(cfg,listOf(obj("expiresAt" to (now+28L)),obj("expiresAt" to (now+120L)))))
        assertEquals(1L,refreshAfter(cfg,listOf(obj("expiresAt" to now))))
        val boundary=obj("server_time" to (86400L-5L),"slots" to obj())
        assertEquals(5L,refreshAfter(boundary,emptyList()))
    }
}
