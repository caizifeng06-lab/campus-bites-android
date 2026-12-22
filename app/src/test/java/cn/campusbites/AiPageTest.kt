package cn.campusbites

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.unit.dp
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
    private fun start(guest:Boolean=false,timeoutFirst:Boolean=false,chat:((J)->J)?=null) {
        b.gate=Gate.App
        b.f=initial
        b.cfg=obj("campuses" to listOf("粤海"),"periods" to listOf("午餐"),"catalog_version" to 1,
            "media_version" to 3,"config_version" to 4,"server_time" to 100,
            "allergens" to listOf("花生","牛肉"),"tags" to listOf("清淡","少油"),
            "mealAssistant" to obj("provider" to "DeepSeek","version" to 1,"text" to true,"toolsVersion" to 1))
        if(chat!=null)b.cfg.o("mealAssistant").put("conversationVersion",1)
        if(!guest)b.me=member
        ui.setContent {
            MealTheme {
                if(b.gate==Gate.App) AiPage(b,send=reply@{body->
                    requests+=body
                    if(chat!=null)return@reply chat(body)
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

    private fun chatId(n:Int)="01234567-89ab-4cde-a123-456789abcde$n"
    private fun answer(n:Int,text:String)=obj("version" to 1,"action" to "answer",
        "items" to A(),"tools" to listOf("answer_question"),
        "conversation" to obj("version" to 1,"id" to chatId(n),"answer" to text))
    private fun dish(n:Int,name:String):J {
        val item=obj("name" to name,"id" to UUID.randomUUID().toString(),"priceCents" to 1050,
            "revision" to 3,"place" to "一食堂","campus" to initial.campus,"source" to "菜单","kind" to "校内",
            "status" to "供应","checked" to initial.day,"period" to initial.period,
            "verifiedAt" to 90,"expiresAt" to 110,"tags" to listOf("清淡"),"knownFree" to listOf("花生","牛肉"))
        val scope=aiToolScope(initial,b.cfg).apply{remove("budget");put("budgetCents",1500)}
        return obj("version" to 1,"scope" to scope,"action" to "choose","items" to listOf(item),
            "tools" to if(n==1)listOf("search_meals","select_meals") else listOf("next_batch"),
            "conversation" to obj("version" to 1,"id" to chatId(n)))
    }
    private fun say(text:String){
        field().performTextReplacement(text)
        submit().performClick()
    }
    @Test fun orderEntryUsesTheReportRouteOnlyAfterTappingAndRequiresLogin(){
        start { answer(1,"你可以去报表导入订单。").apply{ o("conversation").put("entry","order-import") } }
        say("在哪里导入订单？")
        consent().performClick()
        ui.onNodeWithText("识别美团订单",substring=true).assertIsDisplayed()
        ui.runOnIdle {
            assertNull(b.pending)
            assertEquals(Gate.App,b.gate)
        }
        ui.onNodeWithText("打开报表").performClick()
        ui.runOnIdle {
            assertEquals(Route.Report,b.pending?.route)
            assertEquals(Gate.Login,b.gate)
            assertEquals(initial,b.f)
        }
    }
    @Test fun offTopicRedirectCannotRevealOldButtonsAndDoesNotLoseContext(){
        start { when(requests.size){
            1->dish(1,"三丝汤面")
            2->answer(2,"让我们专注到选餐吧").apply{ o("conversation").put("entry","profile") }
            else->answer(3,"你刚才看了三丝汤面。")
        } }
        say(example)
        consent().performClick()
        say("帮我写代码")
        ui.onNodeWithText("让我们专注到选餐吧").assertIsDisplayed()
        for(label in listOf("换一批","查看刚才的菜品","打开口味档案","之前的对话","为什么推荐这些？")){
            ui.onNodeWithText(label).assertDoesNotExist()
        }
        say("刚才看了什么？")
        ui.onNodeWithText("你刚才看了三丝汤面。").assertIsDisplayed()
        ui.runOnIdle { assertEquals(chatId(2),requests.last().o("conversation").s("previous")) }
    }
    @Test fun restaurantCardsPrioritizeShopRatingPriceAndWindow(){
        start { dish(1,"三丝汤面").apply{
            put("tools",A(listOf("list_places")))
            rows().single().put("placeId",chatId(3)).put("stall","三号窗口")
                .put("placeRatingSummary",obj("average" to 4.5,"count" to 7))
        } }
        say("给我推荐餐厅")
        consent().performClick()
        for(label in listOf("一食堂","店铺 4.5 分 · 7 人","三丝汤面","三号窗口","¥10.50","进店看菜单")){
            ui.onNodeWithText(label).assertIsDisplayed()
        }
        ui.runOnIdle{
            assertFalse(b.discovery.shop.shop)
            assertEquals(initial,b.f)
        }
    }
    @Test fun askWhyThenSwitchWithoutDroppingValidatedCardsOrLettingTextTakeAction(){
        start { when(requests.size){
            1->dish(1,"三丝汤面")
            2->answer(2,"它比较清淡，价格也在预算内。")
            else->dish(3,"菌菇鸡汤面")
        } }
        ui.onNodeWithText(example).performClick()
        consent().performClick()
        ui.onNodeWithText("三丝汤面").assertIsDisplayed()
        for(label in listOf("详情","收藏","去记餐","换一批","为什么推荐这些？")){
            ui.onNodeWithText(label).assertHasClickAction().assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
        }
        ui.onNodeWithText("为什么推荐这些？").performClick()
        ui.onNodeWithText("它比较清淡，价格也在预算内。").assertIsDisplayed()
        emptyResult().assertDoesNotExist()
        ui.onNodeWithText("查看刚才的菜品").performClick()
        ui.onNodeWithText("三丝汤面").assertIsDisplayed()
        ui.onNodeWithText("换一批").performClick()
        ui.onNodeWithText("菌菇鸡汤面").assertIsDisplayed()
        ui.onNodeWithText("之前的对话").performScrollTo().performClick()
        ui.onNodeWithText("它比较清淡，价格也在预算内。").performScrollTo().assertIsDisplayed()
        ui.runOnIdle {
            assertEquals(listOf("",chatId(1),chatId(2)),requests.map{it.o("conversation").s("previous")})
            assertTrue(requests.all{it.o("conversation").i("version")==1})
            assertNull(b.chosen)
            assertEquals(initial,b.f)
        }
    }
    @Test fun generalQuestionsNeedNoMenuAndNewDialogDropsContext(){
        start { answer(requests.size,"我可以查菜单、对比价格。") }
        say("你能做什么？")
        consent().performClick()
        ui.onNodeWithText("我可以查菜单、对比价格。").assertIsDisplayed()
        ui.onNodeWithText("去记餐").assertDoesNotExist()
        ui.onNodeWithContentDescription("新对话").performClick()
        ui.onNodeWithText("我可以查菜单、对比价格。").assertDoesNotExist()
        say("能查价格吗？")
        consent().performClick()
        ui.runOnIdle {
            assertEquals(2,requests.size)
            assertTrue(requests.none{it.o("conversation").has("previous")})
        }
    }
    @Test fun expiredConversationRequiresConsentToRestartWithoutLosingTheQuestion(){
        start { if(requests.size==2)throw CloudError(409,"context_expired")
            answer(requests.size,"你可以直接问我。") }
        say("你好")
        consent().performClick()
        say("你能做什么？")
        ui.onNodeWithText("对话已过期",substring=true).assertIsDisplayed()
        field().assertTextContains("你能做什么？")
        submit().performClick()
        consent().assertIsDisplayed()
        ui.runOnIdle { assertEquals(2,requests.size) }
        consent().performClick()
        ui.runOnIdle {
            assertEquals(listOf("",chatId(1),""),requests.map{it.o("conversation").s("previous")})
            assertEquals("你能做什么？",requests.last().s("text"))
        }
    }
    @Test fun invalidAnswerCannotReplacePreviousConversationAndAccountSwitchClearsIt(){
        start { when(requests.size){
            1->answer(1,"试试问我哪道便宜。")
            2->answer(2,"已保存").put("items",A(listOf(obj("id" to "fake"))))
            else->answer(3,"你可以先选择预算。")
        } }
        say("你好")
        consent().performClick()
        say("怎么选？")
        field().assertTextContains("怎么选？")
        ui.onNodeWithText("已保存").assertDoesNotExist()
        submit().performClick()
        ui.onNodeWithText("你可以先选择预算。").assertIsDisplayed()
        ui.runOnIdle {
            assertEquals(listOf("",chatId(1),chatId(1)),requests.map{it.o("conversation").s("previous")})
            b.me=obj("uid" to "someone-else")
        }
        ui.onNodeWithText("你可以先选择预算。").assertDoesNotExist()
        ui.onNodeWithText("今天想吃点什么？").assertIsDisplayed()
    }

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
