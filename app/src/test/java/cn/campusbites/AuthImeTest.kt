package cn.campusbites

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "zh-rCN-w600dp-h844dp-xhdpi")
class AuthImeTest {
    @get:Rule val ui = createComposeRule()

    // R01 ui-600-2.0-keyboard.png: usable band y=48..986 at 2 px/dp.
    // Model the remaining constraints after MainActivity's systemBarsPadding + imePadding.
    private fun exercise(register: Boolean, width: Int, scale: Float, shrinkAfterFocus: Boolean) {
        val height = mutableIntStateOf(760)
        var submitted = 0
        var cancelled = 0
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(2f, scale)) {
                MealTheme {
                    Box(Modifier.requiredSize(width.dp, height.intValue.dp).testTag("ime-viewport")) {
                        AuthPage(register, "", false, "", { cancelled++ }, {}) { _, _ -> submitted++ }
                    }
                }
            }
        }
        val account = ui.onNodeWithTag("account")
        val password = ui.onNodeWithTag("password")
        val submit = ui.onNodeWithTag("auth-submit")
        account.performClick()
        if (!shrinkAfterFocus) ui.runOnIdle { height.intValue = 469 }
        account.performImeAction()
        password.assertIsFocused()
        if (shrinkAfterFocus) ui.runOnIdle { height.intValue = 469 }
        ui.waitForIdle()
        val viewport = ui.onNodeWithTag("ime-viewport").fetchSemanticsNode().boundsInRoot
        fun fullyVisible(tag: String) {
            val node = ui.onNodeWithTag(tag).fetchSemanticsNode()
            val bounds = node.boundsInRoot
            println("register=$register width=$width scale=$scale $tag visible=$bounds size=${node.size} viewport=$viewport")
            assertTrue("$tag clipped at $width dp x $scale: visible=$bounds, size=${node.size}, viewport=$viewport",
                bounds.top >= viewport.top && bounds.bottom <= viewport.bottom &&
                    bounds.left >= viewport.left && bounds.right <= viewport.right &&
                    bounds.height >= node.size.height - 1 && bounds.width >= node.size.width - 1 &&
                    bounds.height >= 95 && bounds.width >= 95)
        }
        fullyVisible("auth-submit")
        fullyVisible("password")
        submit.assertHasClickAction().assertIsEnabled()
        val switch = if (register) "已有账号，去登录" else "没有账号，去注册"
        ui.onNodeWithText(switch).performScrollTo().assertIsDisplayed().assertHeightIsAtLeast(48.dp)
        fullyVisible("auth-submit")
        account.performScrollTo().assertIsDisplayed()
        submit.performScrollTo().assertIsDisplayed()
        ui.runOnIdle { height.intValue = 760 }
        ui.onNodeWithText("返回").performScrollTo().performClick()
        ui.runOnIdle {
            assertEquals(0, submitted)
            assertEquals(1, cancelled)
        }
    }

    @Test fun loginWithVisibleImeAt600dp() = exercise(false,600,2f,false)
    @Test fun registrationWithVisibleImeAt600dp() = exercise(true,600,2f,false)
    @Test fun openingImeAfterPasswordFocus() = exercise(false,390,2f,true)
    @Test fun narrowRegistrationOnResize() = exercise(true,320,2f,true)
    @Test fun normalLogin() = exercise(false,390,1f,false)
    @Test fun normalLoginSmall() = exercise(false,320,1f,false)
    @Test fun normalLoginWide() = exercise(false,600,1f,false)
    @Test fun normalRegistrationSmall() = exercise(true,320,1f,false)
    @Test fun normalRegistration() = exercise(true,390,1f,false)
    @Test fun normalRegistrationWide() = exercise(true,600,1f,false)
    @Test fun mediumLoginSmall() = exercise(false,320,1.3f,false)
    @Test fun mediumLogin() = exercise(false,390,1.3f,false)
    @Test fun mediumLoginWide() = exercise(false,600,1.3f,false)
    @Test fun mediumRegistrationSmall() = exercise(true,320,1.3f,false)
    @Test fun mediumRegistration() = exercise(true,390,1.3f,false)
    @Test fun mediumRegistrationWide() = exercise(true,600,1.3f,false)
    @Test fun largeLoginSmall() = exercise(false,320,2f,false)
    @Test fun largeRegistration() = exercise(true,390,2f,false)
    @Test fun tabToNarrowRegistration() = exercise(true,320,2f,false)
    @Test fun tabToLargeLogin() = exercise(false,390,2f,false)
}
