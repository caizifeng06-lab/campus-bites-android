package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class CloudStateTest {
    private fun version(n:Int=9)=obj("catalog_version" to n,"media_version" to n,
        "config_version" to n,"schema_version" to 2)

    @Test fun changedTasteMustNotReturnToTheOldHomeFooter(){
        val b=Bites().apply { gate=Gate.App }
        val scope=MealScope("甲","2026-12-21","午餐")
        fun snapshot(rev:Int,budget:Int?)=Snapshot(version(),scope,
            obj("uid" to "student","revision" to rev,"profile" to obj("budget" to budget)),
            J(),emptyList())
        fun footer()=b.scroll().also { it.dispatchRawDelta(500f); assertTrue(it.value>0) }
        b.accept(snapshot(1,12))
        val pos=footer()
        b.stack=listOf(Target(Route.Home),Target(Route.Profile))
        b.back()
        assertSame(pos,b.scroll())
        b.accept(snapshot(1,12))
        assertSame(pos,b.scroll())
        for ((index,budget) in listOf(18,null,18).withIndex()){
            b.stack=listOf(Target(Route.Home),Target(Route.Profile))
            b.accept(snapshot(index+2,budget))
            b.stack=listOf(Target(Route.Home))
            assertEquals("new recommendation should start at the top",0,b.scroll().value)
            footer()
        }
    }

    @Test fun successfulRetryReturnsToMainConditionsInsteadOfTheOldFooter(){
        val b=Bites().apply { gate=Gate.App }
        val snapshot=Snapshot(version(),MealScope("甲","2026-12-21","午餐"),J(),J(),emptyList())
        b.accept(snapshot)
        b.scroll().dispatchRawDelta(550f)
        assertEquals(550,b.scroll().value)
        b.failed=true
        b.accept(snapshot)
        assertFalse(b.failed)
        assertEquals("recovered to footer",0,b.scroll().value)
    }

    @Test fun publicReviewVersionCannotGoBackOrDisappear(){
        val state=Bites()
        fun accept(cfg:J)=state.accept(Snapshot(cfg,MealScope("甲","2026-12-21","午餐"),J(),J(),emptyList()))
        accept(version())
        accept(version().put("rating_version",8))
        for(malformed in listOf(7,8.5,"9",0,J.NULL)){
            assertThrows(CloudError::class.java){accept(version().put("rating_version",malformed))}
        }
        assertThrows(CloudError::class.java){accept(version())}
        accept(version().put("rating_version",9))
    }
    @Test fun refreshMakesOldSelectionUnwritableAndExplainsTheChange(){
        val state=Bites()
        val f=MealScope("甲","2026-12-21","午餐")
        fun row(n:Int,cents:Int)=obj("id" to "old","revision" to n,"priceCents" to cents,
            "status" to "供应","name" to "盖饭")
        fun load(n:Int,dish:J)=state.accept(Snapshot(version(n),f,J(),obj("items" to listOf(dish)),listOf(dish)))
        load(8,row(8,1000))
        state.chosen=row(8,1000)
        load(9,row(9,1100))
        assertNull(state.chosen)
        assertTrue(state.error.contains("¥10 → ¥11"))
        state.chosen=row(9,1100)
        load(10,row(10,1100).put("status","售罄"))
        assertNull(state.chosen)
        assertTrue(state.error.contains("售罄"))
    }

    @Test fun offPageChoiceRequiresIndependentEligibilityAndClock(){
        val state=Bites()
        val f=MealScope("甲","2026-12-21","午餐")
        val dish=obj("id" to "off-page","revision" to 4,"priceCents" to 1000,
            "status" to "供应","expiresAt" to 15)
        fun load(now:Int,checked:J?)=state.accept(Snapshot(version().put("server_time",now),f,
            J(),J(),listOf(dish),checked))
        load(12,null)
        state.chosen=dish
        load(13,dish)
        assertEquals(dish,state.chosen)
        load(14,null)
        assertNull(state.chosen)
        state.chosen=dish
        load(15,dish)
        assertNull(state.chosen)
    }

    @Test fun intentionalBlockReleasesChoiceWithoutClaimingMenuChanged(){
        val state=Bites()
        val f=MealScope("甲","2026-12-21","午餐")
        val dish=obj("id" to "first","name" to "盖饭","status" to "供应")
        state.accept(Snapshot(version(),f,J(),obj("items" to listOf(dish)),emptyList()))
        state.chosen=dish
        state.accept(Snapshot(version(),f,obj("blocked" to listOf("first")),J(),listOf(dish)))
        assertNull(state.chosen)
        assertEquals("",state.error)
    }

    @Test fun oldOrMixedReceiptPicturesMustNotReachComposition(){
        val b=Bites()
        val scope=MealScope("甲","2026-12-21","午餐")
        fun accept(head:J,row:Any){
            val record=obj("id" to "bill","offer" to "offer","media_version" to row)
            val private=head.put("uid","student").put("meals",A(listOf(record))).put("revision",1)
            assertEquals(1,private.rows("meals").size)
            b.accept(Snapshot(version().put("campus","甲"),scope,private,J(),emptyList()))
        }
        assertThrows(CloudError::class.java){accept(version(8),8)}
        assertThrows(CloudError::class.java){accept(version(),8)}
        assertThrows(CloudError::class.java){accept(version(),9.1)}
        accept(version().put("campus","乙").put("config_version",2),9)
        assertThrows(CloudError::class.java){accept(version().put("campus","甲").put("config_version",2),9)}
    }

    @Test fun blankProfileUsesTheDefaultCampusPolicy(){
        val cfg=version().put("campus","甲").put("campuses",A(listOf("甲","乙")))
        val old=version().put("campus","").put("config_version",8).put("meals",A())
        assertThrows(CloudError::class.java){checkReceiptMedia(cfg,old)}
        checkReceiptMedia(cfg,old.put("config_version",9))
    }

    @Test fun versionIsAnIntegerNotATruncatedNumber(){
        for(key in pins+"schema_version"){
            val value=version()
            assertThrows(key,CloudError::class.java){
                checkPins(value,version().put(key,value.i(key)+0.25))
            }
        }
    }

    @Test fun replacingTheWholeSnapshotCannotResurrectAnOldMenu(){
        val state=Bites()
        fun accept(v:J,who:String="one",rev:Int=5,campus:String="A"){
            val next=Snapshot(v,MealScope(campus),obj("uid" to who,"revision" to rev),J(),emptyList())
            state.accept(next)
        }
        accept(version())
        for(key in pins){
            assertThrows(key,CloudError::class.java){accept(version(10).put(key,8))}
            assertEquals(9,state.cfg.i(key))
        }
        assertThrows(CloudError::class.java){accept(version(),rev=4)}
        assertThrows(CloudError::class.java){accept(version(),"other")}
        assertThrows(CloudError::class.java){accept(version(2),campus="B")}
        accept(version(10).put("config_version",2),campus="B")
        assertThrows(CloudError::class.java){accept(version(10).put("config_version",8))}
        state.logout()
        accept(version(1),"other",0)
    }
}
