package cn.campusbites

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.*
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.*
import org.robolectric.shadow.api.Shadow

// Keep the real editor, validation and click handlers. Stub just the two network boundaries.
@Implements(Bites::class,isInAndroidSdk=false)
class JournalTransport {
    var result=J()
    val previews=mutableListOf<J>()
    val writes=mutableListOf<J>()
    @Implementation fun fetch(path:String,body:J?,done:(J)->Unit){
        check(path=="/v2/preview")
        previews.add(requireNotNull(body))
        done(result)
    }
    @Implementation fun save(resource:String,data:J,success:String,next:Route?,afterMeal:MealScope?){
        check(resource=="meals")
        writes.add(data)
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xhdpi",shadows=[JournalTransport::class],
    instrumentedPackages=["cn.campusbites.Bites"])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class JournalReviewLayoutTest {
    @get:Rule val ui=createAndroidComposeRule<ComponentActivity>()
    private lateinit var transport:JournalTransport
    private lateinit var b:Bites
    private fun tap(label:String)=ui.onNodeWithText(label).performScrollTo().performClick()
    private fun start(width:Int,height:Int,scale:Float,route:Route=Route.Eat){
        b=Bites()
        transport=Shadow.extract(b)
        val scope=MealScope("粤海","2026-12-21","午餐",exclude=setOf("花生"))
        val dish=obj("id" to "00000000-0000-0000-0000-000000000001","revision" to 3,
            "priceCents" to 1400,"name" to "香菇滑鸡饭","place" to "一食堂","stall" to "03 号窗口",
            "spec" to "份","category" to "饭类","source" to "维护复核","kind" to "校内","campus" to scope.campus,
            "checked" to scope.day,"period" to scope.period,"status" to "供应","verifiedAt" to 1,"expiresAt" to 3601)
        val pins=obj("schema_version" to 2,"catalog_version" to 3,"config_version" to 1,"media_version" to 2,
            "campus" to scope.campus,"day" to scope.day,"period" to scope.period)
        fun candidate(reason:String)=J(pins.toString()).put("state","ok")
            .put("items",A(listOf(J(dish.toString()).put("reasons",A(listOf(reason))))))
        transport.result=J(pins.toString()).put("base",4).put("before",candidate("已筛除忌口和配料未知项"))
            .put("after",candidate("按反馈优先少油")).put("next",candidate("预算内"))
            .put("message","首选未变，仍符合本餐条件。按反馈优先少油、近期吃过、已筛除忌口和配料未知项、清淡、预算内")
        b.cfg=pins.put("ratings",A(listOf("喜欢","一般"))).put("notes",A(listOf("太油")))
            .put("actions",A(listOf("仅记录","以后少油")))
        b.me=obj("uid" to "demo","revision" to 4)
        b.f=scope
        b.chosen=dish
        val target=when(route){
            Route.Manual -> Target(Route.Manual)
            Route.Records -> {
                val old=obj("id" to "old","name" to "手填午餐","priceCents" to 1300,"rating" to "喜欢",
                    "day" to scope.day,"period" to scope.period,"source" to "手填")
                b.me.put("meals",A(listOf(old)))
                Target(Route.Records,id="old")
            }
            else -> Target(Route.Eat,dish)
        }
        b.stack=listOf(Target(Route.Home),target)
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density,scale)){
                MealTheme{ Box(Modifier.requiredSize(width.dp,height.dp)){Journal(b)} }
            }
        }
        if(route!=Route.Eat)return
        tap("喜欢")
        tap("太油")
        tap("以后少油")
        tap("试算推荐变化")
        ui.onNodeWithText("云端试算 · 尚未保存").assertExists()
        assertEquals(1,transport.previews.size)
        assertTrue(transport.writes.isEmpty())
    }
    private fun controls(){
        val density=ui.density.density
        val boxes=listOf("确认保存","继续修改").map { label->
            val node=ui.onNodeWithText(label).assertHasClickAction().assertIsEnabled()
                .assertHeightIsAtLeast(48.dp).fetchSemanticsNode()
            val bounds=node.boundsInRoot
            assertTrue("$label visible ${bounds.height/density} dp of ${node.size.height/density} dp",
                bounds.height>=node.size.height-1 && bounds.width>=node.size.width-1)
            bounds
        }
        assertFalse(boxes.first().overlaps(boxes.last()))
        val gap=boxes.first().left-boxes.last().right
        assertTrue("Accidental adjacent touch risk",gap>=8*density)
    }
    private fun review(width:Int,height:Int,scale:Float){
        start(width,height,scale)
        ui.onNodeWithText("核对这餐").assertIsDisplayed()
        ui.onNodeWithText("香菇滑鸡饭").assertIsDisplayed()
        ui.onNodeWithText("一食堂 · 03 号窗口 · 份 · ¥14").assertIsDisplayed()
        controls()
        val last=ui.onNodeWithText("按当前供应",substring=true)
        if(scale==1f) fullyAboveActions(last)
        fullyAboveActions(last.performScrollTo())
        controls()
        ui.onNodeWithText("继续修改").performClick()
        ui.onNodeWithText("太油").assertIsSelected()
        assertTrue(transport.writes.isEmpty())
    }
    // SWAP-05 captures 780x1688. Between toolbar y144 and bottom navigation y1454 remain 655dp.
    @Test fun trialAtSwapSize()=review(390,655,1f)
    @Test fun enlargedTrialInNarrowWindow()=review(320,480,2f)
    @Test fun trialAtPrimarySize()=review(411,725,1f)
    @Config(qualifiers="zh-rCN-w411dp-h914dp-560dpi")
    @Test fun highDensityPrimaryScreen(){
        assertEquals(3.5f,ui.density.density,0.001f)
        review(411,725,1f)
    }
    private fun fullyAboveActions(line:SemanticsNodeInteraction){
        val node=line.assertIsDisplayed().fetchSemanticsNode()
        assertTrue("Trial text clipped",node.boundsInRoot.height>=node.size.height-1)
        assertTrue(node.boundsInRoot.bottom<=ui.onNodeWithText("继续修改").fetchSemanticsNode().boundsInRoot.top)
    }
    @Test fun releaseKeepReleaseThenSaveOnce(){
        start(390,655,1f)
        for((index,keep) in listOf(false,true,false).withIndex()){
            val choice=if(keep)"继续避开" else "仅本餐避开"
            val name=if(keep)"香菇滑鸡饭" else "菌菇汤面"
            transport.result=J(transport.result.toString())
            transport.result.o("next").rows().first().put("name",name)
            tap(choice)
            ui.onNodeWithText(choice).assertIsSelected()
            assertEquals(index+2,transport.previews.size)
            assertEquals(keep,transport.previews.last().getBoolean("keep"))
            assertTrue(transport.writes.isEmpty())
            fullyAboveActions(ui.onNodeWithText("结束本餐后 · "+name))
            controls()
        }
        ui.runOnIdle{b.busy=true}
        ui.onNodeWithText("确认保存").assertIsNotEnabled().performTouchInput{click()}
        ui.onNodeWithText("继续修改").assertIsNotEnabled()
        assertTrue(transport.writes.isEmpty())
        ui.runOnIdle{b.busy=false}
        ui.onNodeWithText("确认保存").performTouchInput{click()}
        ui.runOnIdle{
            val saved=transport.writes.single()
            assertEquals("以后少油",saved.s("action"))
            assertEquals(b.chosen?.id(),saved.s("offer"))
        }
    }
    @Test fun keyboardSizedViewportScrollsWithoutSavingAndBackKeepsDraft(){
        start(320,176,2f)
        controls()
        ui.onNodeWithText("结束本餐后",substring=true).performScrollTo().assertIsDisplayed()
        controls()
        ui.runOnIdle{ui.activity.onBackPressedDispatcher.onBackPressed()}
        ui.onNodeWithText("确认吃过").assertIsDisplayed()
        ui.onNodeWithText("太油").assertIsSelected()
        assertTrue(transport.writes.isEmpty())
    }
    @Test fun manualPriceAndNameSurviveCancel(){
        start(390,655,1f,Route.Manual)
        ui.onAllNodes(hasSetTextAction())[0].performTextInput("手填午餐")
        ui.onAllNodes(hasSetTextAction())[2].performTextInput("12.50")
        tap("预览就餐记录")
        controls()
        ui.onNodeWithText("手填午餐").assertIsDisplayed()
        ui.onNodeWithText("¥12.5").assertIsDisplayed()
        ui.onNodeWithText("继续修改").performTouchInput{click()}
        ui.onNodeWithText("手填午餐").assertExists()
        ui.onNodeWithText("12.50").assertExists()
        assertTrue(transport.writes.isEmpty())
    }
    @Test fun editBackAndCancelWithdrawalPreserveTheOriginalRecord(){
        start(390,655,1f,Route.Records)
        tap("一般")
        tap("预览就餐记录")
        controls()
        ui.runOnIdle{ui.activity.onBackPressedDispatcher.onBackPressed()}
        ui.onNodeWithText("一般").assertIsSelected()
        ui.runOnIdle{ui.activity.onBackPressedDispatcher.onBackPressed()}
        ui.onNodeWithText("记录详情").assertIsDisplayed()
        tap("撤回反馈")
        ui.onNodeWithText("确认撤回").assertHasClickAction()
        tap("取消")
        ui.onNodeWithText("确认撤回").assertDoesNotExist()
        ui.onNodeWithText("喜欢").assertExists()
        assertTrue(transport.writes.isEmpty())
    }
}
