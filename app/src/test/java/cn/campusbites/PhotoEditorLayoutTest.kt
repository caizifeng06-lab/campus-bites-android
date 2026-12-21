package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.semantics.Role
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
    private fun consentForm(height:Int=724,scale:Float=1f){
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(2f,scale)){
                MealTheme {
                    Box(Modifier.requiredSize(360.dp,height.dp)){
                        var agreed by remember{ mutableStateOf(false) }
                        val agreement:@Composable ()->Unit={
                            Row(Modifier.fillMaxWidth().heightIn(min=48.dp).toggleable(agreed,role=Role.Checkbox){agreed=it}){
                                Checkbox(agreed,null)
                                Text("我确认无私人信息，同意将照片与署名交给食间审核，通过后公开展示一年，可撤回。",
                                    Modifier.padding(start=8.dp),style=MaterialTheme.typography.bodyMedium)
                            }
                        }
                        PhotoEditor("核对投稿",agreed,true,{reviews++},{cancelled++},agreement){
                            Spacer(Modifier.height(618.dp))
                        }
                    }
                }
            }
        }
    }

    @Test fun completeConsentIsReadableBeforeConfirmation(){
        consentForm()
        val consent=ui.onNode(isToggleable())
        val button=visibleAction().assertIsNotEnabled()
        val visible=consent.fetchSemanticsNode().boundsInRoot.height/2f
        assertTrue("visible consent only $visible dp",visible>=48f)
        val full=consent.getUnclippedBoundsInRoot()
        assertEquals((full.bottom-full.top).value,visible,1f)
        consent.assertIsOff().performClick().assertIsOn()
        button.assertIsEnabled()
        consent.performClick().assertIsOff()
        button.assertIsNotEnabled()
        assertEquals(0,reviews)
    }
    @Test fun compactConsentAndReviewRemainReachableWithDoubleType(){
        consentForm(230,2f)
        ui.onNode(isToggleable()).performScrollTo().assertIsOff().performClick()
        ui.onNodeWithText("核对投稿").performScrollTo().assertIsEnabled().performClick()
        assertEquals(1,reviews)
        ui.onNodeWithText("取消并返回").performScrollTo().performClick()
        assertEquals(1,cancelled)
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
