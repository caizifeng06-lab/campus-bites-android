package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Rule
import org.junit.Test
import org.junit.Assert.*
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.util.UUID

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class OfferReviewTest{
    @get:Rule val ui=createComposeRule()
    private val offer=UUID.randomUUID().toString()
    private val place=UUID.randomUUID().toString()
    @Test fun rejectWrongBranchAndPrivateFields(){
        fun page()=obj("rating_version" to 9,"items" to emptyList<J>(),"summary" to obj("count" to 0),
            "target" to obj("kind" to "offer","name" to "盖饭","campus" to "甲","id" to offer,
                "placeId" to place,"place" to "一食堂"))
        val first=reviewPage(page(),offer,"offer")
        for((key,value) in listOf("placeId" to "", "place" to "  ", "id" to place)){
            val invalid=page()
            invalid.o("target").put(key,value)
            assertThrows(CloudError::class.java){reviewPage(invalid,offer,"offer")}
        }
        val other=page()
        other.o("target").put("placeId",UUID.randomUUID().toString())
        assertThrows(CloudError::class.java){reviewPage(other,offer,"offer",first)}
        val leaked=obj("id" to UUID.randomUUID().toString(),"revision" to 1,"stars" to 4,"status" to "visible","uid" to "private")
        assertThrows(CloudError::class.java){reviewPage(page().put("items",A(listOf(leaked))),offer,"offer")}
    }
    @Test fun rejectOlderRanksEvenIfPricesAndCatalogMatch(){
        val b=Bites()
        val cfg=obj("catalog_version" to 4,"media_version" to 2,"config_version" to 1,
            "schema_version" to 2,"rating_version" to 8)
        fun accept(v:Any)=b.accept(Snapshot(cfg,MealScope(),J(),obj("rating_version" to v),emptyList()))
        for(v in listOf(7,8.01,"8",J.NULL))assertThrows(CloudError::class.java){accept(v)}
        accept(9)
        assertThrows(CloudError::class.java){accept(8)}
        assertEquals(9,b.rank.i("rating_version"))
    }
    @Test fun personalReviewListNeedsSessionAndReturnsToMine(){
        val route=routeOf("my-reviews")
        assertNotNull(route)
        val b=Bites()
        b.gate=Gate.App
        b.open(Target(route!!))
        assertEquals(Gate.Login,b.gate)
        b.cancel()
        assertEquals(Route.Home,b.route)
    }
    @Test fun guestCannotWriteAndReturnsToExactOffer(){
        val read=routeOf("offer-reviews")
        val write=routeOf("write-offer-review")
        assertNotNull(read)
        assertNotNull(write)
        val b=Bites()
        b.gate=Gate.App
        b.open(Target(read!!,id=offer))
        assertEquals(Gate.App,b.gate)
        b.open(Target(write!!,id=offer))
        assertEquals(Gate.Login,b.gate)
        b.cancel()
        assertEquals(offer,b.target.id)
        assertEquals(read,b.route)
        assertNull(b.pending)
    }
    @Test fun receiptLinksAreDistinctAndNeverPreselectPrivateText(){
        val b=Bites()
        val meal=UUID.randomUUID().toString()
        val row=obj("id" to meal,"offer" to offer,"placeId" to place,"name" to "测试菜",
            "priceCents" to 1300,"comment" to "我的私密笔记")
        b.me=obj("uid" to "tester","role" to "student","meals" to listOf(row))
        ui.setContent{MealTheme{MealResult(b,MealCompletion("request",meal,1),row)}}
        ui.onNodeWithText("评店铺").performScrollTo().assertHasClickAction()
        ui.onNodeWithText("评这道菜").performScrollTo().performClick()
        ui.runOnIdle{
            assertEquals(offer,b.target.id)
            assertEquals(meal,b.target.item!!.s("meal"))
            assertFalse(b.target.item!!.toString().contains("我的私密笔记"))
        }
    }
}
