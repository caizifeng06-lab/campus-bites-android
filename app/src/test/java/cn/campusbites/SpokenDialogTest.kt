package cn.campusbites

import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.*

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class SpokenDialogTest {
    @get:Rule val ui=createAndroidComposeRule<ComponentActivity>()
    private val b=Bites()
    private val sent=mutableListOf<MealScope>()
    private var closed=false
    private var manual=false
    private val initial=MealScope("粤海","2026-12-21","午餐",budget=19,exclude=setOf("牛肉"),
        skipped=listOf("skipped"),seen=setOf("seen"),previous="skipped",action="replace")
    private fun start(records:Int=1,unknown:Int=0,guest:Boolean=false,scale:Float=1f) {
        b.f=initial
        b.cfg=obj("campuses" to listOf("粤海","丽湖"),"periods" to listOf("午餐","晚餐"),
            "tags" to listOf("清淡","少油","香辣","不辣"),"allergens" to listOf("牛肉","花生","香菜"),
            "categories" to listOf("面食","饭类"),"budgets" to listOf(10,12,15,18,20),
            "synonyms" to obj("芫荽" to "香菜"),"placesByCampus" to obj("粤海" to listOf("一食堂")))
        b.rank=obj("yesterdayRecords" to records,"effective" to obj("unknownYesterdayPlaces" to unknown))
        if(!guest)b.me=obj("uid" to "student","profile" to obj("avoids" to listOf("花生")))
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density,scale)){
                MealTheme { Box(Modifier.requiredSize(320.dp,540.dp)) {
                    SpokenEditor(b,{closed=true},{manual=true}){sent+=it;b.busy=true}
                } }
            }
        }
    }
    private fun tap(label:String)=ui.onNodeWithText(label).performScrollTo().performClick()
    private fun say(text:String) {
        ui.onNode(hasSetTextAction()).performTextReplacement(text)
        tap("识别条件")
    }
    private fun submit()=ui.onNodeWithText("按这些条件找")
    @Test fun modelConsentCanBeDismissedAndReopenedWithoutLosingInput(){
        start()
        ui.runOnIdle { b.cfg=J(b.cfg.toString()).put("mealAssistant",obj("provider" to "DeepSeek","text" to true,"version" to 1)) }
        ui.onNode(hasSetTextAction()).performTextReplacement("十五元以内，不吃花生，清淡点")
        repeat(2){
            tap("用 AI 辅助理解")
            ui.onNodeWithText("同意并发送").assertIsDisplayed()
            ui.onNode(hasText("取消") and hasAnyAncestor(isDialog())).performClick()
            ui.onNode(hasSetTextAction()).assertTextContains("十五元以内，不吃花生，清淡点")
        }
        assertTrue(sent.isEmpty())
    }
    @Test fun returnAfterMidnightRequiresReviewAndPreservesFenAndHardLimits(){
        val old=initial.copy(day="2026-12-20",budget=null,fractionalBudgetCents=950,strict=true,
            yesterday=true,anchor="old",lockTag="家常",avoidCategories=setOf("面食"))
        b.spokenReturn=SpokenReturn("九块五，不辣，不吃昨天吃过的",SpokenIntent(),old,emptySet())
        start()
        ui.onNodeWithText("日期已变",substring=true).assertExists()
        assertTrue(sent.isEmpty())
        tap("按这些条件找")
        ui.waitForIdle()
        assertEquals(old.copy(day=initial.day,anchor="",lockTag="",action="rank",
            skipped=emptyList(),seen=emptySet(),previous=""),sent.single())
    }
    @Test fun noWritesBeforeExplicitApplyAndNoProfileMutation(){
        start()
        say("20元，清淡，不要芫荽，不要昨天吃过的")
        ui.onNodeWithText("花生").assertIsSelected().assertIsNotEnabled()
        ui.onNodeWithText("香菜").assertIsSelected()
        tap("15 元")
        assertTrue(sent.isEmpty())
        tap("按这些条件找")
        ui.waitForIdle()
        submit().assertIsNotEnabled()
        assertEquals(listOf(initial.copy(budget=15,light=true,yesterday=true,exclude=setOf("牛肉","香菜"),
            seen=emptySet(),action="rank",previous="")),sent)
        assertEquals(initial,b.f)
        assertEquals(listOf("花生"),b.me.o("profile").strings("avoids"))
    }
    @Test fun unsupportedFoodAndContradictionRequireExplicitCorrection(){
        start()
        say("不要牛奶，预算二十元")
        submit().assertIsNotEnabled()
        ui.onNodeWithText("「不要牛奶」",substring=true).assertExists()
        tap("移除此项")
        tap("按这些条件找")
        assertEquals(20,sent.single().budget)
        assertEquals(setOf("牛肉"),sent.single().exclude)
    }
    @Test fun returnAndManualFallbackLeaveOriginalScopeUntouched(){
        start()
        say("不吃辣，想吃辣")
        submit().assertIsNotEnabled()
        tap("改用手选")
        assertTrue(manual)
        tap("取消")
        assertTrue(closed && sent.isEmpty())
        assertEquals(initial,b.f)
    }
    @Test fun networkFailurePreservesEditedRestrictionsInManualFormUntilCancel(){
        b.f=initial
        b.cfg=obj("campuses" to listOf("粤海"),"periods" to listOf("午餐"),
            "tags" to listOf("清淡","不辣"),"allergens" to listOf("牛肉","花生","香菜"),
            "categories" to listOf("面食","饭类"),"budgets" to listOf(10,12,15,18,20),
            "placesByCampus" to obj("粤海" to listOf("一食堂")),"flags" to J())
        b.rank=obj("effective" to obj("budget" to 19),"items" to emptyList<J>())
        ui.setContent { MealTheme { Home(b) } }
        tap("一句话选餐")
        say("十二元以内，不吃花生")
        ui.runOnIdle{b.error="服务暂不可用，请稍后重试"}
        tap("改用手选")
        ui.onNodeWithText("12 元").assertIsSelected()
        ui.onNodeWithText("花生").assertIsSelected()
        ui.onNodeWithText("牛肉").assertIsSelected()
        tap("取消")
        ui.runOnIdle{assertEquals(initial,b.f)}
    }
    @Test fun missingYesterdayAndStaleEditsBlockSubmission(){
        start(records=0)
        say("不要昨天吃过的")
        submit().assertIsNotEnabled()
        ui.onNodeWithText("昨天没有就餐记录",substring=true).assertExists()
        ui.onNodeWithText("修改原话").performScrollTo().performClick()
        submit().assertDoesNotExist()
        say("十五块五，晚餐")
        tap("按这些条件找")
        assertEquals(1550,sent.single().limitCents)
        assertEquals(1550,sent.single().request().getInt("budgetCents"))
        assertFalse(sent.single().request().has("budget"))
        assertTrue(sent.single().skipped.isEmpty())
        assertEquals("晚餐",sent.single().period)
    }
    @Test fun unverifiedStoresAndGuestCannotSilentlyExcludeYesterday(){
        start(unknown=1)
        say("别去昨天那家，不吃面")
        submit().assertIsNotEnabled()
        tap("排除昨天去过的店")
        tap("按这些条件找")
        assertEquals(setOf("面食"),sent.single().avoidCategories)
        assertFalse(sent.single().yesterdayPlace)
    }
    @Test fun guestDoesNotSendHistoryWithoutIdentity(){
        start(guest=true)
        say("昨天吃过的不要")
        submit().assertIsNotEnabled()
        ui.onNodeWithText("游客",substring=true).assertExists()
        tap("取消")
        assertTrue(sent.isEmpty())
    }
    @Test fun retryPreservesEditableFieldsAndLargeTypeActions(){
        start(scale=2f)
        say("不吃香菜，二十以内，少油")
        submit().performScrollTo().assertIsDisplayed().assertHeightIsAtLeast(48.dp).performClick()
        ui.runOnIdle{b.error="无法连接，请检查网络后重试";b.busy=false}
        ui.onNodeWithText("香菜").assertIsSelected()
        tap("12 元")
        tap("按这些条件找")
        assertEquals(2,sent.size)
        assertEquals(sent.first().copy(budget=12),sent.last())
        assertTrue(sent.last().softLikes.contains("少油"))
        assertEquals(initial,b.f)
    }
}
