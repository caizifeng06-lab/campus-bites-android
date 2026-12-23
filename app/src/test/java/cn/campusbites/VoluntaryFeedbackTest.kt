package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class VoluntaryFeedbackTest{
    @get:Rule val ui=createComposeRule()
    private fun start():Bites {
        val b=Bites()
        b.cfg=obj("catalog_version" to 1,"config_version" to 1,"media_version" to 1,
            "ratings" to listOf("喜欢","一般"),"notes" to listOf("太油"),
            "actions" to listOf("仅记录","只避开这道菜","以后少油"))
        b.f=MealScope("甲","2026-12-21","午餐")
        val offer=obj("id" to "dish","revision" to 3,"priceCents" to 1000,"name" to "午餐测试菜")
        b.chosen=offer
        b.stack=listOf(Target(Route.Home),Target(Route.Eat,offer))
        ui.setContent{MealTheme{Journal(b)}}
        return b
    }
    private fun tap(text:String)=ui.onNodeWithText(text).performScrollTo().performClick()
    @Test fun aFeelingAloneDefaultsToRecordOnly(){
        start()
        tap("太油")
        ui.onNodeWithText("仅记录").assertIsSelected()
        tap("以后少油")
        tap("以后少油")
        ui.onNodeWithText("仅记录").assertIsSelected()
    }
    @Test fun rejectOrphanedOrWrongVersionCounterfactual(){
        val scope=MealScope("甲","2026-12-21","午餐")
        val row=obj("campus" to scope.campus,"day" to scope.day,"period" to scope.period,
            "schema_version" to 2,"catalog_version" to 4,"media_version" to 1,"config_version" to 2,
            "state" to "filtered","items" to emptyList<String>())
        val payload=J(row.toString()).put("base",2).put("before",row).put("after",row)
            .put("next",row).put("message","暂无匹配")
        assertTrue(validEstimate(row,scope,payload,true))
        payload.put("recordOnly",row)
        assertFalse(validEstimate(row,scope,payload,true))
        payload.put("effect",obj("version" to 999))
        assertFalse(validEstimate(row,scope,payload,true))
    }
    @Test fun privateFeedbackHasLocalReviewAndOptionalTrial(){
        val b=start()
        tap("太油")
        ui.onNodeWithText("不改长期口味",substring=true).assertExists()
        ui.onNodeWithText("保存这餐").assertHasClickAction()
        ui.onNodeWithText("试算推荐变化").assertHasClickAction()
        tap("预览就餐记录")
        ui.onNodeWithText("核对这餐").assertExists()
        ui.onNodeWithText("云端试算 · 尚未保存").assertDoesNotExist()
        ui.onNodeWithText("确认保存").assertHasClickAction()
        tap("继续修改")
        ui.onNodeWithText("太油").assertIsSelected()
        ui.runOnIdle{assertFalse(b.busy);assertTrue(b.error.isBlank());assertEquals(0,b.me.length())}
    }
    @Test fun suggestedChangeRequiresExplicitConsentAndValidSource(){
        val b=Bites()
        b.cfg=obj("config_version" to 7)
        b.f=MealScope("甲","2026-12-21","午餐")
        val receipt=obj("id" to "one","name" to "汤面","note" to "太油","action" to "仅记录")
        val second=J(receipt.toString()).put("id","two").put("name","米饭")
        b.me=obj("revision" to 5,"meals" to listOf(receipt,second))
        val suggestion=obj("action" to "以后少油","sources" to listOf("one","two"),
            "campus" to "甲","config_version" to 7,"threshold" to 2,"mealId" to "one")
        b.rank=obj("feedbackSuggestion" to suggestion)
        b.stack=listOf(Target(Route.Mine),Target(Route.Feedback))
        ui.setContent{MealTheme{Journal(b)}}
        tap("应用少油建议")
        ui.onNodeWithText("确认应用").assertHasClickAction()
        tap("取消")
        ui.onNodeWithText("确认应用").assertDoesNotExist()
        ui.runOnIdle{
            assertEquals("仅记录",receipt.s("action"))
            b.rank=obj("feedbackSuggestion" to J(suggestion.toString()).put("campus","乙"))
        }
        ui.onNodeWithText("应用少油建议").assertDoesNotExist()
    }
    @Test fun trialNeverCombinesDifferentMenusOrOwners(){
        val f=MealScope("甲","2026-12-21","午餐")
        val record=obj("campus" to f.campus,"day" to f.day,"period" to f.period,
            "schema_version" to 2,"catalog_version" to 4,"media_version" to 1,"config_version" to 2,
            "state" to "filtered","items" to emptyList<String>())
        val payload=J(record.toString()).put("before",record).put("after",record)
            .put("next",record).put("message","没有合适的菜").put("base",5)
        assertTrue(validEstimate(record,f,payload,true))
        assertFalse(validEstimate(record,f,payload.put("next",J(record.toString()).put("catalog_version",4.5)),true))
        assertFalse(validEstimate(record,f,payload.put("next",J(record.toString()).put("campus","乙")),true))
        assertTrue(validEstimate(record,f,payload.put("next",J.NULL),false))
        assertFalse(validEstimate(record,f,payload.put("base",2.5),false))
    }
    @Test fun avoidOneDishIsNotAChangeToAllSimilarFood(){
        start()
        tap("只避开这道菜")
        ui.onNodeWithText("不影响同类其他菜品",substring=true).assertExists()
        tap("以后少油")
        ui.onNodeWithText("只避开这道菜").assertIsNotSelected()
        ui.onNodeWithText("以后少油").assertIsSelected()
        tap("以后少油")
        ui.onNodeWithText("不改长期口味",substring=true).assertExists()
    }
}
