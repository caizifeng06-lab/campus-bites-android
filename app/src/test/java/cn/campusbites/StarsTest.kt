package cn.campusbites

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w320dp-h812dp-xxhdpi")
class StarsTest {
    @get:Rule val ui=createComposeRule()
    private val id="00000000-0000-4000-8000-000000000001"
    private fun six()=obj("count" to 6,"average" to 4.3,"sample" to "充足",
        "distribution" to listOf(0,0,0,4,2))

    @Test fun partialFillUsesDisplayedMeanAndRendersNoWithheldData(){
        val s=six()
        val mean=checkNotNull(s.publishedAverage())
        assertEquals(4.3,mean,0.0)
        assertEquals(listOf(1f,1f,1f,1f),List(4){starFill(mean,it)})
        assertEquals(.3f,starFill(mean,4),.0001f)
        assertEquals(0f,starFill(4.0,4),0f)
        assertEquals(1f,starFill(5.0,4),0f)
        assertEquals(.6f,starFill(4.6,4),.0001f)
        assertEquals(listOf(2,4,0,0,0),s.publishedDistribution())
        for (bad in listOf(six().put("count",4),six().put("sample","样本少"),
            six().put("average",J.NULL),six().put("average",5.1),six().put("count",0))){
            assertNull(bad.publishedAverage())
            assertTrue(bad.publishedDistribution().isEmpty())
        }
        for (bad in listOf(listOf(4,2),listOf(1,0,0,4,2),listOf(1,-1,0,4,2),listOf(0,0,"0",4,2))){
            assertTrue(six().put("distribution",A(bad)).publishedDistribution().isEmpty())
        }
    }

    @Test fun fiveIndependentControlsAt320dp(){
        ui.setContent{MealTheme{
            var stars by remember{mutableIntStateOf(0)}
            Column { StarInput(stars,true){stars=it} }
        }}
        for(n in 1..5)ui.onNodeWithText("$n 星").assertIsNotSelected().assertHasClickAction()
            .assertWidthIsAtLeast(48.dp).assertHeightIsAtLeast(48.dp)
        for(n in 5 downTo 1){
            ui.onNodeWithText("$n 星").performClick().assertIsSelected()
            ui.onNodeWithText(starDescription(n)).assertIsDisplayed()
            ui.onAllNodes(isSelected()).assertCountEquals(1)
        }
    }

    @Test fun readOnlySummaryHasNoRatingActions(){
        ui.setContent{MealTheme{Column{RatingOverview(six())}}}
        ui.onNodeWithText("4.3").assertIsDisplayed()
        ui.onNodeWithText("6 人评价").assertIsDisplayed()
        ui.onNodeWithContentDescription("5 星 · 2 人").assertIsDisplayed()
        ui.onNodeWithContentDescription("4 星 · 4 人").assertIsDisplayed()
        ui.onNodeWithContentDescription("1 星 · 0 人").assertIsDisplayed()
        ui.onAllNodes(hasClickAction()).assertCountEquals(0)
    }

    @Test fun emptyPreviewDistinguishesOwnOnlyAndStarOnly(){
        fun page(count:Int,mine:Boolean)=obj("summary" to obj("count" to count),"mineVisible" to mine,
            "preview" to true,"hasText" to true)
        assertEquals("还没有人评价",page(0,false).reviewEmptyLabel())
        assertEquals("目前只有你的评价",page(1,true).reviewEmptyLabel())
        assertEquals("其他人暂时只评了星级",page(2,true).reviewEmptyLabel())
        assertEquals("其他人暂时只评了星级",page(1,false).reviewEmptyLabel())
        assertEquals("没有其他人写下短评",page(2,false).put("preview",false).reviewEmptyLabel())
    }

    @Test fun writeSuccessReturnsToReadWithoutDuplicatingItOrLeakingAcrossObjects(){
        val b=Bites().apply{gate=Gate.App}
        val owner=obj("uid" to "first","role" to "student")
        val write=Target(Route.WriteOffer,id=id)
        val read=write.copy(route=Route.OfferReviews)
        val detail=Target(Route.Detail,id=id)
        b.me=owner
        b.stack=listOf(detail,write)
        b.finishReview(write,owner,b.epoch+1)
        b.finishReview(write,obj("uid" to "other"),b.epoch)
        b.finishReview(write.copy(id="other"),owner,b.epoch)
        assertEquals(listOf(detail,write),b.stack)
        b.finishReview(write,owner,b.epoch)
        assertEquals(listOf(detail,read),b.stack)
        b.stack=listOf(detail,read,write)
        b.finishReview(write,owner,b.epoch)
        assertEquals(listOf(detail,read),b.stack)
    }

    @Test fun detailPreviewHidesOldCommentOnAccountOrTargetChangeAndRecovers(){
        val b=Bites().apply{gate=Gate.App}
        val second="00000000-0000-4000-8000-000000000002"
        val active=androidx.compose.runtime.mutableStateOf(id)
        var attempts=0
        ui.setContent{MealTheme{
            ReviewPreview(b,active.value,place=true){kind,target->
                check(kind=="place")
                if(target==second && attempts++==0)throw CloudError(503,"unavailable")
                val mine=target==id && b.member
                val row=obj("stars" to 4,"at" to 1735689600000L,"tags" to listOf("出餐快"),
                    "comment" to if(target==id)"一楼的汤很好喝" else "二楼的米饭很香")
                obj("summary" to obj("count" to 1),"mineVisible" to mine,"preview" to true,
                    "items" to if(mine)emptyList<J>() else listOf(row))
            }
        }}
        ui.onNodeWithText("一楼的汤很好喝").assertIsDisplayed()
        ui.onNodeWithText("匿名同学").assertIsDisplayed()
        ui.onNodeWithText("出餐快").assertIsDisplayed()
        ui.onNodeWithText("01/01").assertIsDisplayed()
        ui.onNodeWithText("4 星").assertIsDisplayed()
        ui.onNodeWithContentDescription("看店评 · 全部 1 条").assertHasClickAction()
        ui.runOnIdle{b.me=obj("uid" to "student","role" to "student")}
        ui.onNodeWithText("目前只有你的评价").assertIsDisplayed()
        ui.onNodeWithText("一楼的汤很好喝").assertDoesNotExist()
        ui.runOnIdle{active.value=second}
        ui.onNodeWithText("评价暂时没读到").assertIsDisplayed()
        ui.onNodeWithText("还没有人评价").assertDoesNotExist()
        ui.onNodeWithText("重试").performClick()
        ui.onNodeWithText("二楼的米饭很香").assertIsDisplayed()
        ui.onNodeWithText("一楼的汤很好喝").assertDoesNotExist()
        ui.onNodeWithContentDescription("看店评 · 全部 1 条").performClick()
        ui.runOnIdle{
            assertEquals(Route.PlaceReviews,b.route)
            assertEquals(second,b.target.id)
        }
    }

    @Test fun guestOpensRightEntityWithoutOpeningEditor(){
        val b=Bites().apply{gate=Gate.App}
        ui.setContent{MealTheme{Column{
            RatingEntry(b,six(),id)
            RatingEntry(b,six(),id,place=true)
        }}}
        ui.onNodeWithContentDescription("查看菜品口碑",substring=true).assertHeightIsAtLeast(48.dp).performClick()
        ui.runOnIdle{
            assertEquals(Gate.App,b.gate)
            assertEquals(Route.OfferReviews,b.route)
            assertEquals(id,b.target.id)
        }
        ui.onNodeWithContentDescription("查看店铺口碑",substring=true).performClick()
        ui.runOnIdle{
            assertEquals(Gate.App,b.gate)
            assertEquals(Route.PlaceReviews,b.route)
            assertEquals(id,b.target.id)
        }
    }
}
