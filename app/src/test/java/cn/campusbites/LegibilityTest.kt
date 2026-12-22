package cn.campusbites

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.text.TextLayoutResult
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
@Config(sdk = [35], qualifiers = "zh-rCN-w600dp-h844dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class LegibilityTest {
    @get:Rule val ui = createComposeRule()
    private val size = mutableStateOf(390 to 1f)
    private val scope = MealScope("粤海", "2026-12-21", "午餐")
    private val layouts = listOf(320, 390, 411, 600).flatMap { w -> listOf(1f, 1.3f, 2f).map { w to it } }

    private fun lines(label: String): List<String> {
        val results = mutableListOf<TextLayoutResult>()
        ui.onNodeWithText(label, useUnmergedTree = true).performSemanticsAction(
            SemanticsActions.GetTextLayoutResult
        ) { it(results) }
        val text = results.single()
        assertEquals(label, text.layoutInput.text.text)
        // Paragraph width includes the unoccupied horizontal space on short lines.
        assertTrue(text.multiParagraph.height <= text.size.height)
        return (0 until text.lineCount).map {
            assertFalse(text.isLineEllipsized(it))
            assertTrue(text.getLineRight(it) - text.getLineLeft(it) <= text.size.width)
            label.substring(text.getLineStart(it), text.getLineEnd(it, visibleEnd = true)).trim()
        }.also { println("${size.value} lines=$it") }
    }

    private fun render(content: @androidx.compose.runtime.Composable () -> Unit) {
        ui.setContent {
            val (width, scale) = size.value
            CompositionLocalProvider(LocalDensity provides Density(2f, scale)) {
                MealTheme {
                    Box(Modifier.requiredSize(width.dp, 760.dp)) { content() }
                }
            }
        }
    }

    @Test fun loginDescriptionNeverEndsWithOneCharacter() {
        render { AuthPage(false, "", false, "", {}, {}) { _, _ -> } }
        for (layout in layouts) {
            ui.runOnIdle { size.value = layout }
            val displayed = lines("管理你的口味和就餐记录")
            assertTrue("$layout login $displayed", displayed.last().length > 1)
            ui.onNodeWithTag("auth-submit").assertIsDisplayed()
        }
    }

    private fun dish(n: Int) = obj(
        "name" to if (n == 1) "番茄滑蛋饭" else "香菇滑鸡饭", "id" to n.toString(),
        "category" to "饭类", "place" to "一食堂", "stall" to "03 号窗口", "windowId" to "03",
        "priceCents" to if (n == 1) 1000 else 1400, "spec" to "份", "period" to scope.period,
        "checked" to scope.day, "status" to "供应", "source" to "隔离测试", "date" to scope.day,
        "verifiedAt" to 43200, "expiresAt" to 46800, "matches" to true,
        "tags" to listOf("清淡", "家常", "不辣"), "matchReason" to "比预算少 5 元",
        "ratingSummary" to obj("count" to 0), "placeRatingSummary" to obj("count" to 0)
    )

    @Test fun offerReasonKeepsPriceAndUnitTogether() {
        val main = "5 道中价格最低 · 比预算少 5 元"
        val other = "符合条件的 5 道之一 · 比预算少 1 元"
        val cents = "符合条件的 5 道之一 · 比预算少 0.25 元"
        val b = Bites().apply {
            f = scope
            cfg = obj("flags" to obj("showReasons" to true), "homeSections" to listOf("备选"))
            rank = obj("effective" to obj("budget" to 15),
                "items" to listOf(dish(1).put("shortReason", main), dish(2).put("shortReason", other),
                    dish(3).put("name", "时蔬饭").put("priceCents", 1475).put("shortReason", cents)))
        }
        val candidates=b.rank.rows()
        val featured=androidx.compose.runtime.mutableIntStateOf(0)
        render { Destinations(0, {}) { ReasonLink(b,candidates[featured.intValue]){} } }
        val broken = mutableListOf<String>()
        for (layout in layouts) {
            ui.runOnIdle { size.value = layout }
            for ((index,reason) in listOf(main, other, cents).withIndex()) {
                ui.runOnIdle { featured.intValue=index }
                val displayed = lines(reason)
                if (!displayed.last().endsWith(reason.substringAfter("比预算少 "))) broken += "$layout $displayed"
            }
        }
        assertTrue("split number and unit $broken", broken.isEmpty())
    }

    // R01 compare-price.png: 780px wide; toolbar and bottom navigation leave about 629dp.
    @Test fun swipeRevealsEntireCompareExitAndTappingItEndsComparison() = compareExit(390, 1f)

    @Test fun compareExitRemainsReachableOnNarrowLargeType() = compareExit(320, 2f)

    private fun compareExit(width: Int, scale: Float) {
        val b = Bites().apply {
            f = scope
            gate = Gate.App
            stack = listOf(Target(Route.Discover), Target(Route.Compare))
            discovery.first(dish(1))
            comparison = obj("items" to listOf(dish(1), dish(2)), "differenceCents" to -400)
        }
        ui.setContent {
            CompositionLocalProvider(LocalDensity provides Density(2f, scale)) {
                MealTheme {
                    Box(Modifier.requiredSize(width.dp, 629.dp)) {
                        if (b.route == Route.Compare) Discovery(b)
                    }
                }
            }
        }
        val exit = ui.onNodeWithText("结束对比")
        val scroll = ui.onNode(hasScrollAction())
        val before = exit.fetchSemanticsNode().boundsInRoot
        for (attempt in 1..10) {
            val current = exit.fetchSemanticsNode()
            if (current.boundsInRoot.height >= current.size.height) break
            scroll.performTouchInput { swipeUp() }
            ui.waitForIdle()
        }
        val node = exit.assertIsDisplayed().assertHasClickAction().assertIsEnabled().fetchSemanticsNode()
        val bounds = node.boundsInRoot
        println("Compare exit ${width}dp x $scale before=$before after=$bounds full size=${node.size} scroll=${b.scroll().value}")
        assertTrue(bounds.height >= 96 && bounds.width >= 96)
        assertTrue(bounds.height >= node.size.height - 1 && bounds.width >= node.size.width - 1)
        exit.performTouchInput { click() }
        ui.runOnIdle {
            assertEquals(Route.Discover, b.route)
            assertTrue(b.discovery.left.isEmpty())
        }
    }
}
