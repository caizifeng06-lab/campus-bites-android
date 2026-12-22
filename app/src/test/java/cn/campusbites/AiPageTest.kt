package cn.campusbites

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import java.net.SocketTimeoutException
import java.util.UUID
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
class AiPageTest {
    @get:Rule val ui=createAndroidComposeRule<ComponentActivity>()
    private val b=Bites()
    private val example="十五元以内，清淡点"
    private val initial=MealScope("粤海","2026-12-21","午餐",budget=15,exclude=setOf("花生"))
    private val requests=mutableListOf<J>()
    private val member=obj("uid" to "student","profile" to obj("avoids" to listOf("牛肉")))
    private fun start(guest:Boolean=false,timeoutFirst:Boolean=false) {
        b.gate=Gate.App
        b.f=initial
        b.cfg=obj("campuses" to listOf("粤海"),"periods" to listOf("午餐"),"catalog_version" to 1,
            "media_version" to 3,"config_version" to 4,"server_time" to 100,
            "allergens" to listOf("花生","牛肉"),"tags" to listOf("清淡","少油"),
            "mealAssistant" to obj("provider" to "DeepSeek","version" to 1,"text" to true,"toolsVersion" to 1))
        if(!guest)b.me=member
        ui.setContent {
            MealTheme {
                if(b.gate==Gate.App) AiPage(b,send={body->
                    requests+=body
                    if(timeoutFirst && requests.size==1)throw SocketTimeoutException()
                    val scope=aiToolScope(initial,b.cfg).apply {
                        remove("budget")
                        put("budgetCents",if(body.s("text")==example)1500 else 950)
                        put("light",true)
                    }
                    obj("version" to 1,"scope" to scope,"action" to "choose",
                        "tools" to listOf("search_meals"),"items" to A())
                })
            }
        }
    }
    private fun field()=ui.onNode(hasSetTextAction())
    private fun submit()=ui.onNodeWithContentDescription("发送给 AI")
    private fun consent()=ui.onNodeWithText("同意并发送")
    private fun emptyResult()=ui.onNodeWithText("没有符合条件的菜",substring=true)

    @Test fun welcomeShowsExistingRestrictionsAndDoesNotOfferToRaiseBudget(){
        start()
        ui.onNodeWithText("本餐 ¥15 以内 · 避开花生、牛肉").assertIsDisplayed()
        ui.runOnIdle { b.f=initial.withLimit(950) }
        ui.onNodeWithText("本餐 ¥9.50 以内 · 避开花生、牛肉").assertIsDisplayed()
        ui.onNodeWithText(example).assertDoesNotExist()
        ui.onNodeWithText("9.50 元以内，清淡点").assertIsDisplayed()
        ui.runOnIdle { assertTrue(requests.isEmpty()) }
    }

    @Test fun exampleOpensConsentWithoutFillingAnotherFormAndCancelPreservesDraft(){
        start()
        ui.onNodeWithText("食间 AI").assertIsDisplayed()
        ui.onNodeWithText("今天想吃点什么？").assertIsDisplayed()
        ui.onNodeWithText(example).assertIsDisplayed().performClick()
        consent().assertIsDisplayed()
        ui.onNodeWithText("取消").performClick()
        field().assertTextContains(example)
        submit().assertIsEnabled().performClick()
        consent().assertIsDisplayed()
        ui.runOnIdle { assertTrue(requests.isEmpty()) }
    }

    @Test fun guestRecoversDraftAfterLoginWithoutImplicitTransmission(){
        start(guest=true)
        ui.onNodeWithText(example).performClick()
        ui.runOnIdle {
            assertEquals(Gate.Login,b.gate)
            assertEquals(example,b.spokenReturn?.input)
            b.me=member
            b.gate=Gate.App
        }
        field().assertTextContains(example)
        consent().assertDoesNotExist()
        submit().assertIsEnabled().performClick()
        consent().assertIsDisplayed()
        ui.runOnIdle { assertTrue(requests.isEmpty()) }
    }

    @Test fun privateOrInvalidTextCannotBeSent(){
        start()
        submit().assertIsNotEnabled()
        for(text in listOf("   ","我的学号是12345678","收货地址","饭".repeat(201))){
            field().performTextReplacement(text)
            submit().assertIsNotEnabled()
        }
        field().performTextReplacement("饭".repeat(200))
        submit().assertIsEnabled()
        ui.runOnIdle { assertTrue(requests.isEmpty()) }
    }

    @Test fun emptyResultsPreserveHardLimitsAndNextExplicitRequestHasANewId(){
        start()
        ui.onNodeWithText(example).performClick()
        consent().performClick()
        emptyResult().assertIsDisplayed()
        val next="九块五以内，清淡点"
        field().performTextReplacement(next)
        submit().performClick()
        consent().assertDoesNotExist()
        emptyResult().assertIsDisplayed()
        ui.runOnIdle {
            assertEquals(listOf(example,next),requests.map { it.s("text") })
            assertEquals(2,requests.map { UUID.fromString(it.s("requestId")) }.distinct().size)
            requests.forEach {
                assertEquals(1,it.i("version"))
                assertTrue(it.getBoolean("consent"))
                assertEquals(1500,it.o("scope").limitCents())
                assertEquals(listOf("花生"),it.o("scope").strings("exclude"))
                assertFalse(it.has("uid") || it.has("profile"))
            }
            assertEquals(initial,b.f)
            assertNull(b.chosen)
        }
    }

    @Test fun timeoutKeepsOriginalTextAndOnlyUserCanRetry(){
        start(timeoutFirst=true)
        val request="九块五以内，清淡点"
        field().performTextReplacement(request)
        submit().performClick()
        consent().performClick()
        ui.onNodeWithText("超时",substring=true).assertIsDisplayed()
        field().assertTextContains(request)
        ui.runOnIdle { assertEquals(1,requests.size) }
        submit().performClick()
        emptyResult().assertIsDisplayed()
        ui.runOnIdle {
            assertEquals(listOf(request,request),requests.map { it.s("text") })
            assertEquals(initial,b.f)
        }
    }
}
