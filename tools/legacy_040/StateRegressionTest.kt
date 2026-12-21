package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "zh-rCN-w390dp-h844dp-xhdpi")
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class StateRegressionTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()
    private lateinit var state: AppState

    @Before fun prepare() {
        state = ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20_000) { !state.loading }
        ui.runOnIdle { state.clearPrivate() }
    }

    private fun click(vararg labels: String) {
        for (label in labels) {
            ui.onNodeWithText(label).performClick()
            ui.waitForIdle()
        }
    }

    private fun closeDetail() {
        ui.onNodeWithContentDescription("关闭").performClick()
        ui.waitForIdle()
    }

    @Test fun undoFavoriteKeepsBudgetAndFoodExclusions() {
        click("15元以内", "12元", "口味", "只看清淡", "花生", "应用本餐条件")
        val before = state.filters
        click("番茄滑蛋饭", "收藏")
        assertEquals(setOf("01"), state.me.favorites)
        closeDetail()
        click("撤销")
        ui.onNodeWithText("12元以内").assertIsDisplayed()
        ui.onNodeWithText("清淡").assertIsDisplayed()
        ui.onNodeWithText("宫保鸡丁饭").assertDoesNotExist()
        ui.onNodeWithText("菌菇汤面").assertDoesNotExist()
        assertTrue(state.me.favorites.isEmpty())
        assertEquals(before, state.filters)
        assertEquals(setOf("花生"), state.filters.exclude)
        assertEquals("01", state.ranking.results.single().item.id)
        // Raising the budget must still reject the unknown ingredients in 04.
        click("12元以内", "15元")
        assertEquals(setOf("01", "02"), state.ranking.results.map { it.item.id }.toSet())
    }

    @Test fun blockingAChoiceNeverConfirmsItsReplacement() {
        click("就吃这个", "番茄滑蛋饭", "避雷")
        closeDetail()
        ui.onNodeWithText("确认吃过").assertDoesNotExist()
        ui.onNodeWithText("本餐推荐").assertIsDisplayed()
        ui.onNodeWithText("重新选择", substring = true).assertIsDisplayed()
        assertEquals("03", state.ranking.top.first().item.id)
        assertEquals("", state.filters.chosen)
        assertEquals("", state.filters.preferred)
        assertEquals("", state.me.history.first().chosen)
        assertTrue(state.me.history.none { it.chosen == "03" })
        click("撤销")
        assertTrue(state.me.blocked.isEmpty())
        assertTrue(state.me.meals.isEmpty())
        ui.onNodeWithText("确认吃过").assertDoesNotExist()
        click("卖完了，换一道", "就吃这个", "确认吃过")
        // Skipping 01 prefers 02 at the same window. Blocking 01 above gave the cheaper 03.
        assertEquals("02", state.active?.id)
        assertEquals("02", state.filters.chosen)
        assertTrue(state.me.meals.isEmpty())
    }

    @Test fun manualEntryAndOrdinaryUndoLeaveMealContextIntact() {
        click("午餐", "晚餐", "卖完了，换一道")
        val before = state.filters
        click("记录")
        ui.onNodeWithContentDescription("新建记录").performClick()
        ui.onAllNodes(hasSetTextAction())[0].performTextInput("手填粥")
        click("预览就餐记录", "确认保存")
        assertEquals(before, state.filters)
        click("撤销")
        assertTrue(state.me.meals.isEmpty())
        assertEquals(before, state.filters)
        ui.runOnIdle {
            state.set(state.filters.copy(place = "一食堂"))
            state.feature("03", choose = true)
            val selected = state.filters
            assertEquals("03", selected.chosen)
            state.update(state.me.copy(blocked = setOf("02")), "已避雷")
            state.undo()
            assertEquals(selected, state.filters)
            state.star(demoMenu[2])
            state.undo()
            assertEquals(selected, state.filters)
        }
    }

    @Test fun switchingMenuOrLosingLastCandidateRejectsStaleConfirmation() {
        ui.runOnIdle {
            val item = demoMenu.first()
            state.feature(item.id, choose = true)
            state.confirmMeal(demoMenu[2])
            assertEquals("", state.modal)
            state.set(state.filters.copy(demo = false))
            state.confirmMeal(item)
            assertEquals("", state.modal)
            assertEquals("", state.filters.chosen)
            for (unavailable in listOf(item.copy(status = "暂停供应"), item.copy(price = 18.0))) {
                state.publish(Directory())
                state.set(Filters(budget = 10))
                state.feature(item.id, choose = true)
                assertEquals(item.id, state.filters.chosen)
                val change = Change(unavailable, "价格变更", "价牌", "学生", result = "已采纳")
                state.publish(Directory(changes = listOf(change)))
                assertTrue(state.ranking.results.isEmpty())
                assertEquals("", state.filters.chosen)
                state.feature(item.id, choose = true)
                state.confirmMeal(item)
                assertEquals("", state.modal)
                assertTrue(state.me.meals.isEmpty())
            }
        }
    }

    @Test fun undoRestoresExplicitlyClearedHistoryButKeepsNewRecommendations() {
        ui.runOnIdle {
            state.rememberHistory()
            val before = state.me.history
            assertTrue(before.isNotEmpty())
            state.update(state.me.copy(history = emptyList()), "已清空历史")
            assertTrue(state.me.history.isEmpty())
            state.undo()
            assertEquals(before, state.me.history)

            // A recommendation made while the undo action is visible is independent of the favorite.
            state.star(demoMenu.first())
            state.feature("03", choose = true)
            state.rememberHistory()
            val updated = state.me.history
            assertEquals("03", updated.first().chosen)
            state.undo()
            assertEquals(updated, state.me.history)
            assertTrue(state.me.favorites.isEmpty())
        }
    }
}
