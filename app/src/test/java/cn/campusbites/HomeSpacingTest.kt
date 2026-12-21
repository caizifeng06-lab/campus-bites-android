package cn.campusbites

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.height
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], qualifiers = "zh-rCN-w600dp-h914dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class HomeSpacingTest {
    @get:Rule val ui = createComposeRule()

    private fun open(width: Int = 411, scale: Float = 1f, selected: Boolean = false): Bites {
        fun dish(name: String, stall: String) = obj(
            "id" to stall, "name" to name, "place" to "一食堂", "stall" to stall,
            "priceCents" to 900, "period" to "午餐", "category" to "面食",
            "shortReason" to "比预算少 6 元", "ratingSummary" to obj("count" to 4),
            "placeRatingSummary" to obj("count" to 0)
        )
        val main = dish("牛肉炒河粉", "03 面档")
        val b = Bites().apply {
            gate = Gate.App
            f = MealScope("粤海", "2026-12-21", "午餐")
            cfg = obj("budgets" to listOf(12, 15, 20), "campuses" to listOf("粤海", "丽湖"),
                "periods" to listOf("午餐", "晚餐"), "flags" to obj("showReasons" to true),
                "homeSections" to listOf("条件", "首选", "备选"))
            rank = obj("effective" to obj("budget" to 15), "items" to listOf(main, dish("清汤抄手", "08 面档")))
            if (selected) chosen = main
        }
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(2f, scale)) {
                MealTheme {
                    Box(Modifier.requiredSize(width.dp, 780.dp)) {
                        if (b.gate == Gate.App) Destinations(0, {}) { Home(b) }
                    }
                }
            }
        }
        return b
    }

    private fun frame(label: String, textOnly: Boolean = false) =
        ui.onNodeWithText(label, useUnmergedTree = textOnly).getUnclippedBoundsInRoot()

    private fun gap(description: String, measured: Dp, min: Int = 6, max: Int = 10) {
        println("$description gap $measured")
        assertTrue("$description expected $min..$max dp, got $measured", measured in min.dp..max.dp)
    }

    @Test fun adjustmentIconAndTextHaveEnoughRoom() {
        open()
        // Decorative icon has no independent talkback node. Measure the leading slot
        // between the button's 8dp inset and its actual rendered label.
        for (label in listOf("粤海校区", "调整条件", "换一批", "刷新")) {
            gap(label, frame(label, true).left - frame(label).left - 8.dp, 26, 34)
        }
    }

    @Test fun textInEachAlternativeIsSeparated() {
        open()
        ui.onNodeWithText("清汤抄手").performScrollTo().assertIsDisplayed()
        gap("alternative", frame("一食堂 · 08 面档", true).top - frame("清汤抄手", true).bottom)
    }

    @Test fun fallbackCaptionCanWrapAtDoubleScale() {
        open(320, 2f)
        val captions = ui.onAllNodesWithText("面食 · 类别示意", useUnmergedTree = true)
        captions.assertCountEquals(2)
        for (index in 0..1) {
            val result = mutableListOf<TextLayoutResult>()
            captions[index].performScrollTo().assertIsDisplayed()
                .performSemanticsAction(SemanticsActions.GetTextLayoutResult) { it(result) }
            val layout = result.single()
            val required = layout.multiParagraph.height
            println("Category $index measured=${layout.size} required=$required")
            assertTrue("Category $index clipped ${layout.size}, needs $required", layout.size.height >= required)
        }
        ui.onNodeWithText("选这道").performScrollTo()
        touch("选这道")
    }

    @Test fun groupsRemainDistinctWithoutPushingFirstActionOffscreen() {
        val b = open()
        val action = touch("就吃这个")
        touch("换一道")
        assertTrue(action.getUnclippedBoundsInRoot().height in 48.dp..52.dp)
        assertEquals(0, b.scroll().value)
        gap("margin", frame("牛肉炒河粉").left - ui.onNodeWithTag("bottom").getUnclippedBoundsInRoot().left, 16, 20)
        gap("main → alternatives", frame("换一批").top - frame("卖完了，换一道").bottom, 16, 24)
        gap("budget", frame("15 元 · 默认预算").top - frame("本餐条件").bottom)
        gap("name and window", frame("一食堂 · 03 面档").top - frame("牛肉炒河粉").bottom)
    }

    @Test fun bothMealActionsFitOnOneLineAtDoubleScaleAnd320dp() {
        open(320, 2f)
        ui.onNodeWithText("换一道").performScrollTo()
        val measured = listOf("就吃这个","换一道").associateWith { label ->
            val result = mutableListOf<TextLayoutResult>()
            ui.onNodeWithText(label, useUnmergedTree = true)
                .performSemanticsAction(SemanticsActions.GetTextLayoutResult) { it(result) }
            val layout = result.single()
            println("$label lines=${layout.lineCount}, size=${layout.size}, paragraph=${layout.multiParagraph.width}×${layout.multiParagraph.height}, overflow=${layout.hasVisualOverflow}, frame=${frame(label)}")
            result
        }
        for ((label,result) in measured) {
            assertEquals(label,1,result.single().lineCount)
            assertFalse(label,result.single().hasVisualOverflow)
            touch(label)
        }
        assertEquals(frame("就吃这个").height,frame("换一道").height)
    }

    @Test fun campusAndPeriodSectionsAreVisiblySeparated() {
        open()
        touch("调整条件").performTouchInput { click() }
        gap("campus options", frame("粤海").top - frame("校区").bottom)
        gap("campus → period", frame("餐次").top - frame("粤海").bottom, 16, 24)
        gap("period options", frame("午餐").top - frame("餐次").bottom)
    }

    @Test fun bottomNavigationKeepsCompactHeightAndSeparation() {
        open()
        gap("bottom tabs", frame("发现").left - frame("选餐").right)
        val bar = ui.onNodeWithTag("bottom").getUnclippedBoundsInRoot()
        assertEquals(68.dp, bar.height)
        for (label in listOf("选餐", "发现", "记录", "我的")) {
            touch(label)
            gap(label, frame(label, true).top - frame(label).top - 4.dp - 21.dp)
        }
    }

    private fun touch(label: String): SemanticsNodeInteraction {
        val action = ui.onNodeWithText(label).assertIsEnabled().assertHasClickAction().assertIsDisplayed()
            .assertWidthIsAtLeast(48.dp).assertHeightIsAtLeast(48.dp)
        val node = action.fetchSemanticsNode()
        val bounds = node.boundsInRoot
        println("$label $bounds full=${node.size}")
        assertTrue("$label clipped $bounds", bounds.height >= node.size.height - 1 && bounds.width >= node.size.width - 1)
        return action
    }

    @Test fun guestCanCancelAndExit() = cancelAndExit(411, 1f)
    @Test fun guestCanCancelAndExitAtDoubleScale() = cancelAndExit(320, 2f)
    @Test fun guestCanCancelAndExitAlongsideRail() = cancelAndExit(600, 1.3f)

    private fun cancelAndExit(width: Int, scale: Float) {
        val b = open(width, scale, selected = true)
        fun tap(label: String) {
            ui.onNodeWithText(label).performScrollTo()
            touch(label).performTouchInput { click() }
        }
        tap("调整条件")
        tap("晚餐")
        tap("取消")
        ui.runOnIdle {
            assertEquals("牛肉炒河粉", b.chosen?.s("name"))
            assertEquals("午餐", b.f.period)
        }
        tap("取消选定")
        ui.runOnIdle { assertNull(b.chosen) }
        tap("重置本餐")
        tap("取消")
        tap("退出")
        ui.runOnIdle { assertEquals(Gate.Welcome, b.gate) }
    }
}
