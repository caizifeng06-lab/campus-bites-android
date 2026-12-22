package cn.campusbites

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class MealLayoutTest {
    @get:Rule val ui=createComposeRule()
    private fun start(width:Int=411,scale:Float=1f,chosen:Boolean=false,longFilters:Boolean=false,profile:J?=null){
        val b=Bites()
        if(profile!=null)b.me=obj("uid" to "demo","profile" to profile)
        b.cfg=obj("budgets" to listOf(12,15,20),"campuses" to listOf("甲"),"periods" to listOf("午餐","晚餐"),"flags" to obj("showReasons" to true,"showImages" to true),
            "homeSections" to listOf("条件","首选","备选"),"day" to "2026-12-21")
        if(longFilters)b.cfg.put("budgets",A(listOf(10,12,15,18,20,25,30,40)))
            .put("campuses",A(listOf("甲","乙"))).put("periods",A(listOf("早餐","午餐","晚餐","夜宵")))
            .put("tags",A(listOf("清淡","不辣")))
            .put("allergens",A(listOf("花生","香菜","牛肉","海鲜","鸡蛋","猪肉")))
            .put("ingredientHint","配料可能变化，请到窗口再次确认。")
        b.f=MealScope("甲","2026-12-21","午餐")
        fun sample(id:String)=obj("id" to id,"name" to "测试菜$id","place" to "一食堂",
            "stall" to "03 号窗口","priceCents" to if(id=="1")1200 else 1300,"category" to "饭类","rank" to id.toInt(), "factors" to listOf(obj("source" to "favorites", "key" to "favorite", "points" to 2, "promoted" to true, "withoutRank" to 3, "label" to "已收藏")),"reasons" to listOf("偏好清淡","预算内"))
        b.rank=obj("total" to 5,"explanationVersion" to "explain-1","effective" to obj("budget" to 15),"items" to listOf(sample("1"),sample("2")))
        if(chosen)b.chosen=sample("1")
        ui.setContent {
            val density=androidx.compose.ui.platform.LocalDensity.current
            androidx.compose.runtime.CompositionLocalProvider(
                androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(density.density,scale)
            ){ MealTheme { Box(Modifier.requiredSize(width.dp,if(longFilters)730.dp else 772.dp)){Home(b)} } }
        }
    }
    @Test fun skippedProfileOffersOneQuietWayBack(){
        start(profile=obj("onboardingState" to "skipped"))
        ui.onNodeWithText("补充口味").assertIsDisplayed().assertHasClickAction().assertHeightIsAtLeast(48.dp)
        ui.onNodeWithText("不再提醒").assertDoesNotExist()
        ui.onNodeWithText("就吃这个").assertIsDisplayed()
        ui.onNodeWithText("口味档案").performScrollTo().assertHasClickAction()
    }
    @Test fun incompleteLegacyAccountCanDismissWithoutFillingPreferences(){
        start(profile=obj("onboardingState" to ""))
        ui.onNodeWithText("补充口味").assertIsDisplayed().assertHasClickAction()
        ui.onNodeWithText("不再提醒").performScrollTo().assertHasClickAction()
    }
    @Test fun completedOrExistingPreferencesDoNotPrompt(){
        start(profile=obj("likes" to listOf("清淡")))
        ui.onNodeWithText("补充口味").assertDoesNotExist()
        ui.onNodeWithText("不再提醒").assertDoesNotExist()
    }
    @Test fun guestHasNoPersonalPrompt(){
        start()
        ui.onNodeWithText("补充口味").assertDoesNotExist()
        ui.onNodeWithText("不再提醒").assertDoesNotExist()
    }
    @Test fun largeTextLeavesPriorityToMealAndKeepsReturnReachable(){
        start(320,2f,profile=obj("onboardingState" to "skipped"))
        ui.onNodeWithText("就吃这个").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("补充口味").performScrollTo().assertHasClickAction().assertIsDisplayed()
    }
    @Test fun largeTypeAvoidsSingleCharacterWrapInSmallHeader(){
        start(320,2f)
        ui.onNodeWithText("午餐").assertIsDisplayed()
        ui.onNodeWithText("15 元").assertIsDisplayed()
        ui.onNodeWithText("默认预算").assertIsDisplayed()
        ui.onNodeWithText("调整条件").assertIsDisplayed().assertHeightIsAtLeast(48.dp)
        ui.onNodeWithText("就吃这个").performScrollTo().assertIsDisplayed()
    }
    @Test fun ordinaryRecordIsVisibleBeforeOptionalFeedback(){
        start(chosen=true)
        ui.onNodeWithText("吃过了，记一餐").assertHasClickAction().assertIsDisplayed()
        ui.onNodeWithText("记餐并反馈").assertHasClickAction()
        ui.onNodeWithText("预览就餐记录").assertDoesNotExist()
    }
    @org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
    @Test fun applyRemainsVisibleAfterEditingLongFilters()=checkApply(411,1f)
    @org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
    @Test fun largeTypeScrollsConditionsAboveApply()=checkApply(320,2f)
    private fun checkApply(width:Int,scale:Float){
        start(width,scale,chosen=true,longFilters=true)
        ui.onNodeWithText("调整条件").performScrollTo().performClick()
        fun checkBounds(){
            val button=ui.onNodeWithText("应用条件").assertHasClickAction().assertIsDisplayed()
                .assertHeightIsAtLeast(48.dp).fetchSemanticsNode()
            check(button.boundsInRoot.height>=button.size.height-1) { "Clipped apply action" }
        }
        checkBounds()
        ui.onNodeWithText("晚餐").performScrollTo().performClick()
        ui.onNodeWithText("切换后会清空",substring=true).assertIsDisplayed()
        checkBounds()
        ui.onNodeWithText("用餐地点").performScrollTo().assertIsDisplayed()
        checkBounds()
        ui.onNodeWithText("取消").performScrollTo().performClick()
        ui.onNodeWithText("本餐已选").assertIsDisplayed()
    }
    @Test fun changeMealWithoutCancellingFirst(){
        start(chosen=true)
        ui.onNodeWithText("调整条件").performScrollTo().performClick()
        ui.onNodeWithText("取消").performClick()
        ui.onNodeWithText("本餐已选").assertIsDisplayed()
    }
    @Test fun reasonExpandsAndClosesWithoutChangingSelection(){
        start()
        ui.onNodeWithContentDescription("为什么推荐测试菜1").assertHasClickAction().performClick()
        ui.onNodeWithText("去掉这项会排第 3",substring=true).assertIsDisplayed()
        ui.onNodeWithText("调整本餐").assertHasClickAction()
        ui.onNodeWithText("收起依据").performClick()
        ui.onNodeWithText("去掉这项会排第 3",substring=true).assertDoesNotExist()
        ui.onNodeWithText("就吃这个").assertIsDisplayed()
    }
    @Test fun immediatelyChooseWithoutAPhotoOrScrolling(){
        start()
        ui.onNodeWithText("就吃这个").assertIsDisplayed().assertHeightIsAtLeast(48.dp)
        ui.onNodeWithText("换一道").assertIsDisplayed().assertHeightIsAtLeast(48.dp)
        ui.onNodeWithText("午餐吃什么？").assertIsDisplayed()
        ui.onNodeWithText("测试菜1").assertIsDisplayed()
        ui.onNodeWithText("3 元",substring=true).assertIsDisplayed()
    }
}
