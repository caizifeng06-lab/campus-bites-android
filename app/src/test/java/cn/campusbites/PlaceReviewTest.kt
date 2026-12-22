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
class PlaceReviewTest {
    @get:Rule val ui=createComposeRule()
    @Test fun smallOrInconsistentSamplesNeverShowAnAverage(){
        fun summary(n:Int,mean:Double)=obj("count" to n,"average" to mean,"sample" to "充足")
        assertEquals("暂无评分",summary(0,4.0).ratingLabel())
        assertEquals("4 人 · 样本少",summary(4,4.6).ratingLabel())
        assertEquals("4.0 分 · 5 人",summary(5,4.0).ratingLabel())
        assertEquals("4.6 分 · 5 人",summary(5,4.6).ratingLabel())
        assertFalse(summary(5,6.0).ratingLabel().contains("分 ·"))
        assertFalse(summary(5,4.0).put("sample","样本少").ratingLabel().contains("分 ·"))
    }
    @Test fun publicContributionRequiresExplicitStarsAndConfirmation(){
        val b=Bites()
        var writes=0
        ui.setContent{MealTheme{
            androidx.compose.foundation.layout.Column{
                RatingEditor(b,J(),listOf("出品稳定"),"",{}, {writes++})
            }
        }}
        ui.onNodeWithText("发布评价").assertIsNotEnabled()
        ui.onNodeWithText("2 星").performClick()
        ui.onNodeWithText("出品稳定").performClick()
        ui.onNodeWithText("发布评价").performClick()
        ui.onNodeWithText("2 星 · 出品稳定").assertIsDisplayed()
        ui.onNodeWithText("短评（选填）").assertDoesNotExist()
        assertEquals(0,writes)
        ui.onNodeWithText("取消").performClick()
        assertEquals(0,writes)
        ui.onNodeWithText("发布评价").performClick()
        ui.onNodeWithText("确认发布").performClick()
        assertEquals(1,writes)
    }
    @Test fun pageCannotMixBranchesOrVersions(){
        val place=UUID.randomUUID().toString()
        val item=obj("id" to UUID.randomUUID().toString(),"revision" to 1,"stars" to 3,"status" to "visible")
        fun page()=obj("target" to obj("id" to place,"name" to "食堂","campus" to "粤海","kind" to "place"),
            "rating_version" to 8,"items" to listOf(item),"summary" to obj("count" to 1))
        val valid=reviewPage(page(),place,"place")
        assertThrows(CloudError::class.java){reviewPage(page(),UUID.randomUUID().toString(),"place")}
        assertThrows(CloudError::class.java){reviewPage(page().put("rating_version",8.25),place,"place")}
        assertThrows(CloudError::class.java){reviewPage(page(),place,"place",valid)}
        assertEquals(409,assertThrows(CloudError::class.java){reviewPage(page().put("rating_version",9),place,"place",valid)}.status)
        item.put("status","hidden")
        assertThrows(CloudError::class.java){reviewPage(page(),place,"place")}
    }
    @Test fun namesakesShowTheirBranchCodeOnTheCard(){
        ui.setContent{MealTheme{RatingLabel(obj("count" to 0,"branchCode" to "122A35"))}}
        ui.onNodeWithText("暂无评分").assertIsDisplayed()
        ui.onNodeWithText("分店编号 122A35").assertIsDisplayed()
    }
    @Test fun guestCanReadButCannotPublish(){
        val read=routeOf("place-reviews")
        val write=routeOf("write-place-review")
        assertNotNull(read)
        assertNotNull(write)
        assertFalse(read!!.locked)
        assertTrue(write!!.locked)
        val b=Bites()
        b.gate=Gate.App
        val place=UUID.randomUUID().toString()
        b.open(Target(read,id=place))
        b.open(Target(write,id=place))
        assertEquals(Gate.Login,b.gate)
        assertEquals(place,b.pending?.id)
        b.cancel()
        assertEquals(Gate.App,b.gate)
        assertEquals(read,b.route)
        assertEquals(place,b.target.id)
        assertNull(b.pending)
    }
    @Test fun maintainerHasASeparateQueue(){
        val b=Bites()
        b.me=obj("uid" to "test","role" to "maintainer","user" to "lab","scopes" to listOf("粤海"))
        b.f=MealScope("粤海","2026-12-21","午餐")
        b.stack=listOf(Target(Route.Mine))
        ui.setContent{MealTheme{Content(b)}}
        ui.onNodeWithText("评价审核").performScrollTo().assertHasClickAction()
        ui.onNodeWithText("审核").performScrollTo().assertHasClickAction()
    }
}
