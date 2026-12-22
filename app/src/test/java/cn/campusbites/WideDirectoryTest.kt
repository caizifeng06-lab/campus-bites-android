package cn.campusbites

import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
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
class WideDirectoryTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()
    private val place = "11111111-0000-4000-8000-000000000001"
    private val scope = MealScope("粤海", "2026-12-21", "午餐")
    private val size = mutableStateOf(600 to 1f)

    private fun render(content: @androidx.compose.runtime.Composable () -> Unit) {
        ui.setContent {
            val (width, scale) = size.value
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, scale)) {
                MealTheme {
                    Box(Modifier.requiredSize(width.dp, 740.dp)) {
                        Destinations(1, {}) { content() }
                    }
                }
            }
        }
    }

    @Test fun shopStaysBesideDirectoryAtSixHundredIncludingNavigation() {
        // Lack of version pins fails request construction before any network call.
        // Both search fields must be usable even while recovering from a failed read.
        val b = Bites()
        b.discovery.enter(place)
        render { DirectoryList(b) }
        for (width in listOf(600, 599)) for (scale in listOf(1f, 1.3f, 2f)) {
            ui.runOnIdle { size.value = width to scale }
            val wide = width == 600
            ui.onNodeWithTag(if (wide) "rail" else "bottom").assertIsDisplayed()
            for (name in listOf("选餐", "发现", "记录", "我的")) {
                ui.onNode(hasText(name) and hasAnyAncestor(hasTestTag(if (wide) "rail" else "bottom")))
                    .assertIsDisplayed().assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
            }
            val fields = ui.onAllNodes(hasSetTextAction())
            fields.assertCountEquals(if (wide) 2 else 1)
            if (wide) {
                val left = fields[0].assertIsDisplayed().fetchSemanticsNode().boundsInRoot
                val right = fields[1].assertIsDisplayed().fetchSemanticsNode().boundsInRoot
                assertTrue(left.right < right.left && left.bottom > right.top)
            }
            ui.onNodeWithContentDescription("返回发现").assertHasClickAction()
                .assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
        }
    }

    private fun id(i: Int) = place.dropLast(2) + i.toString().padStart(2, '0')
    private fun card(i: Int) = obj(
        "placeId" to id(i), "place" to "同名分店", "campus" to scope.campus,
        "total" to 1, "available" to 0, "matched" to 0, "kind" to "校内",
        "ratingSummary" to obj("branchCode" to "分区$i", "count" to 5, "average" to 4.0 + i * .1)
    )

    private fun dish(i: Int) = obj(
        "id" to id(20 + i), "placeId" to id(i), "campus" to scope.campus, "kind" to "校内",
        "place" to "同名分店", "name" to "第${i}店番茄滑蛋饭配新鲜时蔬和菌菇汤",
        "windowId" to id(40 + i), "stall" to "03 号窗口", "spec" to "份",
        "source" to "合成目录", "priceCents" to 1000 + i, "status" to "待核实", "revision" to 1,
        "ratingSummary" to obj("count" to i)
    )

    private fun fixture(request: J): J {
        val branch = (1..9).firstOrNull { id(it) == request.s("placeId") }
        val items = if (branch == null) (1..9).map(::card) else listOf(dish(branch))
        return obj("day" to scope.day, "period" to scope.period, "campus" to scope.campus,
            "version" to "isolated", "total" to items.size, "items" to items,
            "store" to branch?.let(::card))
    }

    private fun directory() = Bites().apply {
        f = scope
        cfg = obj("catalog_version" to 1, "config_version" to 1, "media_version" to 1)
        menu = (1..9).map(::dish)
    }

    @Test fun longShopNameDoesNotPushSearchOrMenuOffscreen() {
        val b = directory()
        val name = "粤海校区学生餐厅".repeat(10)
        size.value = 600 to 2f
        b.discovery.enter(place)
        render {
            DirectoryList(b) { request ->
                fixture(request).apply {
                    if (request.has("placeId")) o("store").put("place", name)
                }
            }
        }
        ui.onNodeWithContentDescription("搜这家店的菜或窗口").assertIsDisplayed().assertHeightIsAtLeast(48.dp)
        ui.onAllNodes(hasScrollToIndexAction())[1].assertIsDisplayed().assertHeightIsAtLeast(144.dp)
        ui.onNode(hasText(name) and hasAnyAncestor(hasScrollToIndexAction())).assertIsDisplayed()
        ui.onAllNodes(hasScrollToIndexAction())[1].performScrollToIndex(2)
        ui.onNodeWithText(dish(1).s("name")).assertIsDisplayed()
        ui.onNodeWithText("菜品 1 人 · 样本少").assertIsDisplayed()
    }

    @Test fun switchSameNamedStoresAndReturnToScrolledList() {
        val b = directory()
        render { DirectoryList(b, ::fixture) }
        fun store(i: Int) = ui.onNode(hasText("分店编号 分区$i") and hasClickAction())
        for (scale in listOf(1f, 1.3f, 2f)) {
            ui.runOnIdle { size.value = 600 to scale }
            ui.onAllNodes(hasSetTextAction()).assertCountEquals(1)
            ui.onNode(hasScrollToIndexAction()).performScrollToIndex(2)
            store(2).assertHasClickAction().assertIsDisplayed().assertHeightIsAtLeast(48.dp).performClick()
            ui.onAllNodes(hasSetTextAction()).assertCountEquals(2)
            ui.onNodeWithText("评店铺").assertIsDisplayed().assertHasClickAction()
                .assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
            ui.onNodeWithText("菜品 2 人 · 样本少").performScrollTo().assertIsDisplayed()
            ui.runOnIdle {
                assertEquals(id(2), b.discovery.shop.placeId)
                assertEquals(2, b.discovery.list.firstVisibleItemIndex)
            }
            store(3).assertIsDisplayed().performClick()
            ui.runOnIdle { assertEquals(id(3), b.discovery.shop.placeId) }
            ui.onAllNodesWithText("4.3 分 · 5 人").assertCountEquals(2)
            ui.onNodeWithText("菜品 2 人 · 样本少").assertDoesNotExist()
            ui.onAllNodes(hasScrollToIndexAction())[1].performScrollToIndex(2)
            ui.onNodeWithText(dish(3).s("name")).assertIsDisplayed().assertHasClickAction()
            ui.onNodeWithText("菜品 3 人 · 样本少").assertIsDisplayed()
            if (scale == 1.3f) ui.onNodeWithContentDescription("返回发现").performClick()
            else ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }
            ui.onAllNodes(hasSetTextAction()).assertCountEquals(1)
            ui.runOnIdle {
                assertFalse(b.discovery.shop.shop)
                assertEquals(2, b.discovery.list.firstVisibleItemIndex)
            }
        }
    }
}
