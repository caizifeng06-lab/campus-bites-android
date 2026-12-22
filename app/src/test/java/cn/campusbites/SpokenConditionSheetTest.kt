package cn.campusbites

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class SpokenConditionSheetTest {
    @get:Rule val ui=createComposeRule()
    private val original=MealScope("粤海","2026-12-21","午餐",budget=15)
    private val b=Bites().apply {
        gate=Gate.App
        f=original
        cfg=obj("campuses" to listOf("粤海","丽湖"),"periods" to listOf("午餐","晚餐"),
            "tags" to listOf("清淡","少油","不辣"),"allergens" to listOf("花生","香菜"),
            "categories" to listOf("面食"),"budgets" to listOf(12,15,20))
    }
    private val submitted=mutableListOf<MealScope>()
    private var cancelled=false
    private fun enter(text:String,enlarged:Boolean=false){
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(2f,if(enlarged)2f else 1f)){
                MealTheme {
                    Box(Modifier.requiredSize(if(enlarged)320.dp else 411.dp,if(enlarged)540.dp else 820.dp)){
                        SpokenEditor(b,{cancelled=true},{}){submitted+=it}
                    }
                }
            }
        }
        ui.onNode(hasSetTextAction()).performTextReplacement(text)
        ui.onNodeWithText("识别条件").performScrollTo().performClick()
        ui.onNodeWithText(text).assertIsDisplayed()
    }
    private fun apply()=ui.onNodeWithText("按这些条件找").assertHeightIsAtLeast(48.dp)

    @Test fun exactBudgetIsEditableBeforeApplyAndInvalidChangeBlocksTheAction(){
        enter("九块五以内，清淡，不吃花生")
        ui.onNodeWithText("已识别",substring=true).assertIsDisplayed()
        val field=ui.onNodeWithContentDescription("预算上限，单位元").assertTextContains("9.50")
        ui.onNodeWithText("花生").assertIsSelected()
        field.performTextReplacement("9.499")
        apply().assertIsNotEnabled()
        field.performTextReplacement("9.49")
        ui.onNodeWithText("已修改",substring=true).assertIsDisplayed()
        assertTrue(submitted.isEmpty())
        apply().performClick()
        val selected=submitted.single()
        assertEquals(949,selected.limitCents)
        assertTrue(selected.light && "花生" in selected.exclude)
        assertEquals(original,b.f)
    }

    @Test fun unknownWordsRequireReviewAndCancelLeavesInitialScopeUntouchedAtDoubleScale(){
        enter("9.51元以内，不要牛奶",enlarged=true)
        apply().assertIsNotEnabled()
        ui.onNodeWithText("待核对",substring=true).performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("移除此项").performScrollTo().performClick()
        apply().assertIsEnabled()
        ui.onNodeWithText("取消").performScrollTo().assertHeightIsAtLeast(48.dp).performClick()
        assertTrue(cancelled)
        assertTrue(submitted.isEmpty())
        assertEquals(original,b.f)
    }

    @Test fun guestHasTwoVisibleHistoryOptionsAndSignInCarriesOnlyReviewedDraft(){
        val originalPhrase="今天想吃清淡一点，预算20元，不要昨天吃过的。"
        enter(originalPhrase)
        apply().assertIsNotEnabled()
        ui.onNodeWithText("这次不排除昨天").assertIsDisplayed().assertHasClickAction()
        ui.onNodeWithText("登录并继续").assertIsDisplayed().performClick()
        assertEquals(Gate.Login,b.gate)
        assertEquals(originalPhrase,b.spokenReturn?.input)
        val draft=requireNotNull(b.spokenReturn).draft
        assertTrue(draft.yesterday && draft.light)
        assertEquals(2000,draft.limitCents)
        assertTrue(submitted.isEmpty())
    }
}
