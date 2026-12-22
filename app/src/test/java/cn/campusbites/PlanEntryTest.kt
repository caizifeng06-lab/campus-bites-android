package cn.campusbites

import androidx.compose.material3.Text
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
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
@Config(sdk=[35], qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class PlanEntryTest {
    @get:Rule val ui=createComposeRule()
    private val cfg=obj("campuses" to listOf("粤海","丽湖"),"budgets" to listOf(12,15,20),
        "placesByCampus" to obj("粤海" to listOf("甲食堂")),"tastes" to listOf("清淡","香辣"),
        "spice" to listOf("不辣","爱辣"),"tags" to listOf("不辣"),"allergens" to listOf("花生"))

    @Test fun anonymousPreviewCanChangeCampusWithoutEnteringOrExposingUnrelatedImages(){
        val source=mutableStateOf<Snapshot?>(null)
        var entered=false
        var requested=""
        ui.setContent {
            MealTheme {
                Welcome({entered=true},{entered=true},{entered=true},preview=source.value,onCampus={requested=it})
            }
        }
        ui.onNodeWithText("游客访问").assertIsDisplayed()
        ui.onNodeWithText("公开评论",substring=true).assertIsDisplayed()
        ui.runOnIdle {
            source.value=Snapshot(cfg,MealScope("粤海"),J(),obj("items" to listOf(
                obj("id" to "dish","place" to "甲·演示","media" to obj("url" to "/v2/media/other/1/x"))
            )),emptyList())
        }
        ui.onNodeWithText("演示",substring=true).assertIsDisplayed()
        ui.onNodeWithContentDescription("暂无图片").assertDoesNotExist()
        ui.onNodeWithText("粤海校区").assertHeightIsAtLeast(48.dp).performClick()
        ui.onNodeWithText("丽湖校区").performClick()
        ui.runOnIdle {
            assertEquals("丽湖",requested)
            assertFalse(entered)
            source.value=null
        }
        ui.onNodeWithText("粤海校区").assertDoesNotExist()
        ui.onNodeWithText("演示",substring=true).assertDoesNotExist()
        ui.onNodeWithText("注册").assertIsDisplayed()
    }

    @Test fun onlyThreeDistinctValidGrantsRemainAndExpiredPhotosDropWithoutFetching(){
        fun dish(id:String,key:String,expiry:Int=1020):J{
            val hash=key.repeat(64)
            return obj("id" to id,"media" to obj("url" to "/v2/media/$id/1/$hash","offerId" to id,
                "sha256" to hash,"revision" to 1,"width" to 40,"height" to 30,
                "status" to "approved","author" to "作者","kind" to "本店实拍",
                "source" to "用户自摄","terms" to "仅授权食间展示","license" to "作者授权",
                "capturedAt" to 950,"validUntil" to expiry))
        }
        val rows=listOf(dish("old","e",999),dish("wrong","f").put("id","other"),
            dish("one","a",1003),dish("two","b"),dish("duplicate","b"),dish("three","c"),dish("four","d"))
        ui.setContent {
            CompositionLocalProvider(LocalServerTime provides 1000L){
                Text(entryPhotos(rows).joinToString(","){it.s("offerId")})
            }
        }
        ui.onNodeWithText("one,two,three").assertExists()
        ui.mainClock.advanceTimeBy(3500)
        ui.onNodeWithText("two,three,four").assertExists()
    }

    @Test fun directBudgetValidatesAndPreservesCentsWhenEdited(){
        val writes=mutableListOf<J>()
        ui.setContent { MealTheme { FirstProfile(cfg,false,"",null){writes+=it} } }
        val field=ui.onNodeWithContentDescription("每餐预算，单位元")
        field.performTextInput("9.499")
        ui.onNodeWithText("按我的口味选餐").assertIsNotEnabled()
        assertTrue(writes.isEmpty())
        field.performTextReplacement("9.49")
        ui.onNodeWithText("按我的口味选餐").assertIsEnabled().performClick()
        assertEquals(949,writes.single().i("budgetCents"))
    }

    @Test fun firstBudgetKeepsCentsAndDoesNotAdoptIllustratedPreferences(){
        var sent=J()
        ui.setContent {
            MealTheme {
                FirstProfile(cfg,false,"",null,{sent=it},photos=listOf(obj("place" to "甲·演示")))
            }
        }
        ui.onNodeWithText("选择忌口").performScrollTo().assertHasClickAction()
        ui.onNodeWithText("清淡").assertIsNotSelected()
        ui.onNodeWithText("15 元").assertIsNotSelected()
        ui.onNodeWithText("更多").performScrollTo().performClick()
        ui.onNodeWithText("自定预算").performScrollTo().performClick()
        ui.onNode(hasSetTextAction()).performScrollTo().performTextInput("9.50")
        ui.onNodeWithText("按我的口味选餐").performClick()
        assertEquals(950,sent.i("budgetCents"))
        assertEquals("",sent.s("campus"))
        assertTrue(sent.strings("likes").isEmpty())
        assertTrue(sent.strings("avoids").isEmpty())
    }
}
