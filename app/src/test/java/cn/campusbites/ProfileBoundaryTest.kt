package cn.campusbites

import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35], qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class ProfileBoundaryTest {
    @get:Rule val ui = createComposeRule()
    private val config = obj(
        "campuses" to listOf("粤海","丽湖"), "budgets" to listOf(12,15,20),
        "defaultBudget" to 15, "placesByCampus" to obj("粤海" to listOf("一食堂")),
        "tastes" to listOf("少油","香辣"), "tags" to listOf("不辣"),
        "spice" to listOf("不辣","爱辣"), "allergens" to listOf("花生"))
    private val pendingFile = Write("profile",obj("data" to obj("budget" to 12,
        "likes" to listOf("少油"),"onboardingState" to "completed")),"",Route.Home)
    private val first = obj("uid" to "first","profile" to obj("campus" to "粤海","budget" to 15,
        "likes" to listOf("香辣"),"onboardingState" to "completed"))

    private fun click(label:String) = ui.onNodeWithText(label).performScrollTo().performClick()
    private fun locked(vararg labels:String) = labels.forEach {
        ui.onNodeWithText(it).assertIsNotEnabled()
    }

    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Test fun skipMoreAndConfirmationControlsKeepFullTouchTargets(){
        ui.setContent { MealTheme { FirstProfile(config,false,"",null){} } }
        val clipped=mutableListOf<String>()
        fun target(label:String) {
            val action=ui.onNodeWithText(label).assertIsDisplayed().assertHasClickAction()
            val rect=action.getUnclippedBoundsInRoot()
            val w=rect.right-rect.left
            val h=rect.bottom-rect.top
            println("$label: $w × $h")
            if(w<48.dp || h<48.dp)clipped+="${label} ($w × $h)"
        }
        listOf("跳过","更多","选择忌口","按我的口味选餐").forEach(::target)
        ui.onNodeWithText("按我的口味选餐").performClick()
        listOf("确认跳过","继续填写").forEach(::target)
        assertTrue("touch targets smaller than 48dp: $clipped",clipped.isEmpty())
    }

    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Test fun profileClearAndItsCancellationHaveFullTouchTargets(){
        val b=Bites().apply { cfg=config; me=first }
        ui.setContent { MealTheme { Profile(b) } }
        val areas=mutableListOf<String>()
        for(label in listOf("清除自填档案","取消")) {
            val action=ui.onNodeWithText(label).performScrollTo().assertIsDisplayed().assertHasClickAction()
            val rect=action.getUnclippedBoundsInRoot()
            val w=rect.right-rect.left
            val h=rect.bottom-rect.top
            println("$label: $w × $h")
            if(w<48.dp || h<48.dp)areas+="${label} ($w × $h)"
            action.performClick()
        }
        assertTrue("touch targets smaller than 48dp: $areas",areas.isEmpty())
        assertEquals(15,b.me.o("profile").i("budget"))
    }

    @Test fun untouchedProfileRequiresExplicitSkipAndNeverWritesEmptyFields() {
        val sent = mutableListOf<J>()
        ui.setContent { MealTheme { FirstProfile(config,false,"",null){sent+=it} } }
        ui.onNodeWithText("按我的口味选餐").performClick()
        assertTrue("Blank form was saved as a completed profile",sent.isEmpty())
        ui.onNodeWithText("继续填写").performClick()
        assertTrue(sent.isEmpty())
        click("少油")
        click("少油")
        ui.onNodeWithText("按我的口味选餐").performClick()
        ui.onNodeWithText("确认跳过").performClick()
        assertEquals(1,sent.single().length())
        assertEquals("skipped",sent.single().s("onboardingState"))
    }

    @Test fun firstProfileLocksExpandedOptionsWhenBusy() = verifyFirst(true)
    @Test fun firstProfileLocksExpandedOptionsWhenReceiptIsUncertain() = verifyFirst(false)
    private fun verifyFirst(saving:Boolean) {
        val busy = mutableStateOf(false)
        val uncertain = mutableStateOf(false)
        var retries=0
        val sent = mutableListOf<J>()
        ui.setContent {
            MealTheme {
                FirstProfile(config,busy.value,"",if(uncertain.value) ({ retries++;busy.value=true }) else null) {
                    sent+=it
                    busy.value=saving
                    uncertain.value=!saving
                }
            }
        }
        for(label in listOf("粤海","选择地点","更多","自定预算")) click(label)
        ui.onNode(hasSetTextAction()).performTextInput("18")
        ui.onNodeWithText("按我的口味选餐").performClick()
        assertEquals(18,sent.single().i("budget"))
        locked("跳过","丽湖","选择地点","一食堂","15 元","自定预算","香辣","完全不吃辣")
        ui.onNodeWithText("常用金额").assertIsNotEnabled()
        if(!saving){
            ui.onNodeWithText("待确认",substring=true).assertIsDisplayed()
            ui.onNodeWithText("核对并重试").performClick()
            ui.onNodeWithText("核对并重试").assertIsNotEnabled()
            assertEquals(1,retries)
        }else ui.onNodeWithText("按我的口味选餐").assertIsNotEnabled()
        assertEquals(1,sent.size)
    }

    @Test fun savedProfileFreezesChoicesWhileSubmittingAndUnlocksOnFailure(){
        val b=Bites().apply { cfg=config; me=first }
        ui.setContent { MealTheme { Profile(b) } }
        click("选择地点")
        click("12 元")
        click("清除自填档案")
        ui.runOnIdle { b.busy=true }
        locked("丽湖","选择地点","一食堂","15 元","自定预算","香辣","完全不吃辣","花生","保存档案","确认清除")
        ui.runOnIdle { b.busy=false; b.error="连接中断" }
        ui.onNodeWithText("12 元").assertIsSelected().assertIsEnabled()
        ui.onNodeWithText("取消").performScrollTo().performClick()
        ui.onNodeWithText("保存档案").assertIsEnabled()
    }

    @Test fun uncertainProfileReentryShowsSubmittedValuesAndPreservesCloudSnapshot(){
        val b=Bites().apply { cfg=config; me=first; uncertain=pendingFile }
        ui.setContent { MealTheme { Profile(b) } }
        ui.onNodeWithText("12 元").assertIsSelected()
        ui.onNodeWithText("少油").assertIsSelected()
        ui.onNodeWithText("香辣").assertIsNotSelected()
        ui.onNodeWithText("粤海").assertIsSelected()
        locked("丽湖","选择地点","12 元","少油","完全不吃辣","花生","保存档案","清除自填档案")
        ui.onNodeWithText("待确认",substring=true).assertIsDisplayed()
        ui.runOnIdle {
            assertEquals(15,b.me.o("profile").i("budget"))
            assertEquals(listOf("香辣"),b.me.o("profile").strings("likes"))
            assertSame(pendingFile,b.uncertain)
        }
    }

    @Test fun pendingClearOfCustomBudgetNeverKeepsTheOldCustomControl(){
        val b=Bites().apply {
            cfg=config
            me=obj("uid" to "first","profile" to obj("budget" to 19))
        }
        ui.setContent { MealTheme { Profile(b) } }
        ui.onNode(hasSetTextAction()).assertTextContains("19")
        click("清除自填档案")
        ui.runOnIdle {
            b.uncertain=Write("profile",obj("data" to obj("budget" to null,
                "onboardingState" to "skipped")),"",Route.Home)
        }
        ui.onNodeWithText("自定预算").assertIsNotSelected().assertIsNotEnabled()
        ui.onNodeWithText("常用金额").assertDoesNotExist()
        assertEquals(19,b.me.o("profile").i("budget"))
        ui.runOnIdle { b.uncertain=null }
        ui.onNode(hasSetTextAction()).assertTextContains("19").assertIsEnabled()
    }

    @Test fun repeatRegistrationInOneFrameSubmitsOnceAndBusyReturnCancelsPendingTarget(){
        val b=Bites().apply {
            gate=Gate.App
            stack=listOf(Target(Route.Home),Target(Route.Detail,id="a"))
            go(Route.Favorite,obj("id" to "a"))
            auth(register=true)
        }
        var submissions=0
        ui.setContent {
            MealTheme {
                if(b.gate==Gate.Register)
                    AuthPage(true,b.pending?.route?.title.orEmpty(),b.busy,"",b::cancel,{}) { _,_ ->
                        submissions++
                        b.busy=true
                    }
            }
        }
        ui.onNodeWithTag("account").performTextInput("student01")
        ui.onNodeWithTag("password").performTextInput("test-credentials")
        val submit=ui.onNodeWithTag("auth-submit").fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        ui.runOnIdle { submit();submit() }
        assertEquals(1,submissions)
        ui.onNodeWithTag("auth-submit").assertIsNotEnabled()
        click("返回")
        ui.runOnIdle {
            assertFalse(b.busy)
            assertEquals(Gate.App,b.gate)
            assertEquals(Route.Detail,b.route)
            assertNull(b.pending)
            assertFalse(b.member)
        }
    }

    @Test fun cancelledPrivateActionReturnsToGuestAndLogoutDropsPriorDraftAndRetry(){
        val b=Bites().apply {
            gate=Gate.App
            stack=listOf(Target(Route.Home),Target(Route.Detail,id="a"))
            f=MealScope("粤海","2026-12-21","午餐",budget=12)
        }
        val original=b.target
        b.go(Route.Favorite,obj("id" to "a"))
        assertEquals(Gate.Login,b.gate)
        b.auth(true)
        assertEquals(Route.Favorite,b.pending?.route)
        b.back()
        assertSame(original,b.target)
        assertEquals(Gate.App,b.gate)
        assertEquals(12,b.f.budget)
        assertNull(b.pending)
        assertFalse(b.member)
        b.cfg=config
        b.me=first
        b.stack=listOf(Target(Route.Home),Target(Route.Profile))
        ui.setContent { MealTheme { key(b.epoch) { Profile(b) } } }
        click("花生")
        ui.runOnIdle {
            b.uncertain=pendingFile
            b.logout()
            b.gate=Gate.App
            b.cfg=config
            b.me=obj("uid" to "second","profile" to obj("onboardingState" to "skipped"))
        }
        assertNull(b.uncertain)
        ui.onNodeWithText("花生").assertIsNotSelected().assertIsEnabled()
        ui.onNodeWithText("香辣").assertIsNotSelected()
        ui.onNodeWithText("12 元").assertIsNotSelected()
        ui.onNodeWithText("保存档案").assertIsNotEnabled()
    }
}
