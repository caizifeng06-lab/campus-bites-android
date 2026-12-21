package cn.campusbites

import androidx.compose.foundation.layout.*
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
@Config(sdk=[35], qualifiers="zh-rCN-w411dp-h914dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PhotoEditorLayoutTest {
    @get:Rule val ui=createComposeRule()
    private var reviews=0
    private var cancelled=0

    private fun open(ready:Boolean,height:Int=724,scale:Float=1f){
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(2f,scale)){
                MealTheme {
                    Box(Modifier.requiredSize(360.dp,height.dp)){
                        PhotoEditor("核对投稿",ready,true,{reviews++},{cancelled++}){
                            // 1440px screenshot at 560dpi shows only the top 25dp of the 50dp button.
                            Spacer(Modifier.height(671.dp))
                        }
                    }
                }
            }
        }
    }
    private fun visibleAction():SemanticsNodeInteraction{
        val button=ui.onNodeWithText("核对投稿").assertHeightIsAtLeast(48.dp)
        val visible=button.fetchSemanticsNode().boundsInRoot.height / 2f
        assertTrue("visible height is only $visible dp",visible>=48f)
        return button
    }
    @Test fun disabledButtonHasAnEntireReadableLabelBeforeConsent(){
        open(false)
        visibleAction().assertIsNotEnabled()
        assertEquals(0,reviews)
    }
    @Test fun completeActionStaysVisibleWhenConsentMakesItAvailable(){
        open(true)
        visibleAction().performClick()
        assertEquals(1,reviews)
        assertEquals(0,cancelled)
    }
    @Test fun compactKeyboardViewportWithLargeTypeCanReachCancelWithoutSubmitting(){
        open(true,170,2f)
        ui.onNodeWithText("取消并返回").performScrollTo().assertIsDisplayed().performClick()
        assertEquals(0,reviews)
        assertEquals(1,cancelled)
    }
}
