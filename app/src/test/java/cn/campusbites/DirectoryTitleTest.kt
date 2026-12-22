package cn.campusbites

import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w600dp-h844dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class DirectoryTitleTest {
    @get:Rule val ui=createAndroidComposeRule<ComponentActivity>()
    private val shop="11111111-0000-4000-8000-000000000001"
    private val viewport=mutableStateOf(600 to 2f)
    private val b=Bites()

    private fun show(campus:String="粤海",longShop:Boolean=false){
        b.f=MealScope(campus,"2026-12-21","午餐")
        b.cfg=obj("catalog_version" to 1,"config_version" to 1,"media_version" to 1,
            "campuses" to listOf(campus,"丽湖"))
        fun page(r:J):J {
            val inside=r.has("placeId")
            val name=if(inside && longShop)"合成食堂".repeat(18) else "合成食堂"
            val card=obj("placeId" to shop,"campus" to campus,"place" to name,"kind" to "校内",
                "total" to 0,"available" to 0,"matched" to 0)
            return obj("campus" to campus,"day" to b.f.day,"period" to b.f.period,"version" to "test",
                "total" to if(inside)0 else 1,"items" to if(inside)emptyList<J>() else listOf(card),
                "store" to card.takeIf{inside})
        }
        ui.setContent {
            val (width,scale)=viewport.value
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density,scale)){
                MealTheme {
                    Box(Modifier.requiredSize(width.dp,708.dp)){
                        Destinations(1,{}){DirectoryList(b){page(it)}}
                    }
                }
            }
        }
    }

    private fun header(stacked:Boolean,compact:Boolean){
        val title=ui.onNode(hasText(if(compact)"发现" else "发现餐厅") and SemanticsMatcher.keyIsDefined(SemanticsProperties.Heading),
            useUnmergedTree=true).assertIsDisplayed()
        val metrics=mutableListOf<TextLayoutResult>()
        title.performSemanticsAction(SemanticsActions.GetTextLayoutResult){it(metrics)}
        val text=metrics.single()
        val area=title.fetchSemanticsNode().boundsInRoot
        val option=ui.onNodeWithText(b.f.campus+"校区").assertIsDisplayed().assertHasClickAction()
            .assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp).fetchSemanticsNode()
        val selector=option.boundsInRoot
        println("viewport=${viewport.value} title=$area lines=${text.lineCount} campus=$selector "+
            "layout=${text.size} overflow=${text.hasVisualOverflow} ellipsis=${text.isLineEllipsized(0)}")
        assertEquals(if(compact)16.sp else 18.sp,text.layoutInput.style.fontSize)
        assertEquals("发现 broke into single characters at ${viewport.value}",1,text.lineCount)
        assertFalse(text.hasVisualOverflow || text.isLineEllipsized(0))
        assertTrue(area.height>=text.size.height-1 && area.width>=text.size.width-1)
        assertTrue(selector.height>=option.size.height-1 && selector.width>=option.size.width-1)
        assertFalse(area.overlaps(selector))
        if(!compact)assertTrue(selector.bottom<=area.top)
        else if(stacked)assertTrue(area.bottom<=selector.top)
        else assertTrue(area.right<=selector.left && area.top<selector.bottom && area.bottom>selector.top)
        val search=ui.onNodeWithContentDescription("搜食堂、窗口、商家或菜名")
            .assertIsDisplayed().assertHeightIsAtLeast(48.dp).fetchSemanticsNode().boundsInRoot
        assertTrue(search.top>=maxOf(area.bottom,selector.bottom))
    }

    private fun enter(){
        ui.onNode(hasText("进店") and hasClickAction()).assertIsDisplayed()
            .assertHeightIsAtLeast(48.dp).performClick()
        ui.onNodeWithContentDescription("返回发现").assertIsDisplayed()
            .assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
    }

    @Test fun enlargedSplitKeepsTheWholeHeadingAndCampus(){
        show(longShop=true)
        enter()
        header(stacked=true,compact=true)
        ui.runOnIdle{b.busy=true}
        ui.onNodeWithText("粤海校区").assertIsNotEnabled()
        ui.runOnIdle{b.busy=false}
        ui.onNodeWithText("粤海校区").performTouchInput{click()}
        ui.onNodeWithText("丽湖校区").assertIsDisplayed().assertHasClickAction()
            .assertHeightIsAtLeast(48.dp)
        ui.onNodeWithText("粤海校区").performClick()
        ui.onNodeWithText("丽湖校区").assertDoesNotExist()
        ui.onNodeWithContentDescription("返回发现").performClick()
        header(stacked=false,compact=false)
        ui.runOnIdle{assertFalse(b.discovery.shop.shop)}
    }

    @Test fun splitAtRegularAndModerateScaleStaysOnOneLine(){
        viewport.value=600 to 1f
        show()
        enter()
        for(scale in listOf(1f,1.3f)){
            ui.runOnIdle{viewport.value=600 to scale}
            header(stacked=false,compact=true)
        }
        ui.runOnIdle{ui.activity.onBackPressedDispatcher.onBackPressed()}
        header(stacked=false,compact=false)
    }

    @Test fun narrowSinglePaneKeepsSingleLineTitleBelowBrandAndCampus(){
        viewport.value=320 to 1f
        show()
        for(width in listOf(411,390,320))for(scale in listOf(1f,1.3f,2f)){
            ui.runOnIdle{viewport.value=width to scale}
            header(stacked=false,compact=false)
        }
        enter()
        ui.onNodeWithContentDescription("返回发现").performClick()
        header(stacked=false,compact=false)
    }

    @Test fun longCampusLabelCannotCollapseTheHeadingOrCoverSearch(){
        viewport.value=600 to 1.3f
        show(campus="南方大学现代工程创新教学园区")
        enter()
        header(stacked=true,compact=true)
        ui.runOnIdle{viewport.value=600 to 2f}
        header(stacked=true,compact=true)
        ui.onNodeWithText(b.f.campus+"校区").performClick()
        ui.onNodeWithText("丽湖校区").assertIsDisplayed()
    }
}
