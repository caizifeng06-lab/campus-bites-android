package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate

class WindowRegressionTest {
    private val day = LocalDate.of(2026, 12, 21)
    private val dish = Offer(
        id = "a", name = "番茄炒蛋", place = "第一食堂", stall = "03 号窗口",
        period = "午餐", checked = day.toString(), status = "供应", price = 10.0
    )
    private val fresh = dish.copy(id = "new", name = "青菜")
    private val nearby = dish.copy(id = "other", place = "第二食堂")
    private val base = listOf(dish, dish.copy(id = "b"), nearby)
    private val group = Directory(members = setOf("reviewer"))

    private fun proposal(item: Offer, operation: String) = Change(item, operation, "现场价牌", "学生")
    private fun Directory.accept(c: Change, menu: List<Offer> = base) =
        copy(changes = listOf(c) + changes).review(c.id, true, "reviewer", "现场核对", menu)

    private fun Directory.recommended(): Set<String> =
        rank(entries(base), Filters(demo = false), Personal(), day).results.map { it.item.id }.toSet()

    @Test fun suspendedWindowRejectsNewIdsAndSupplyEditsButKeepsOtherLocations() {
        for (operation in listOf("窗口暂停", "窗口关闭")) {
            val closed = group.accept(proposal(dish, operation))
            assertEquals(setOf("other"), closed.recommended())
            val existing = closed.entries(base).first()
            val blocked = listOf(
                proposal(fresh, "新增"),
                proposal(fresh.copy(stall = " 03 号窗口 "), "新增"),
                proposal(existing.copy(status = "供应", price = 1.0), "价格变更"),
                proposal(existing.copy(status = "供应"), "核实供应"),
                proposal(existing.copy(status = "供应"), "重新供应")
            )
            for (request in blocked) {
                val reviewed = closed.accept(request)
                assertEquals("版本冲突", reviewed.changes.first().result)
                assertEquals(setOf("other"), reviewed.recommended())
                assertFalse(reviewed.entries(base).any { it.id == fresh.id })
            }
            val other = closed.accept(proposal(fresh.copy(place = nearby.place), "新增"))
            assertEquals(setOf("other", fresh.id), other.recommended())
            val differentCampus = closed.accept(proposal(fresh.copy(campus = "丽湖"), "新增"))
            assertEquals("已采纳", differentCampus.changes.first().result)
        }
    }

    @Test fun pendingChangesCannotCrossClosureOrReopening() {
        val add = proposal(fresh, "新增").copy(at = 1L)
        val price = proposal(dish.copy(price = 1.0), "价格变更")
        val close = proposal(dish, "窗口关闭")
        val closed = group.copy(changes = listOf(add, price, close))
            .review(close.id, true, "reviewer", "现场核对", base)
        assertEquals("版本冲突", closed.review(add.id, true, "reviewer", "核对", base).changes.first().result)
        val restored = closed.accept(proposal(closed.entries(base).first(), "窗口复业"))
        assertEquals(setOf("other"), restored.recommended())
        for (request in listOf(add, price)) {
            val obsolete = restored.review(request.id, true, "reviewer", "核对", base)
            assertEquals("版本冲突", obsolete.changes.first().result)
            assertEquals(setOf("other"), obsolete.recommended())
        }
        val current = restored.entries(base).first()
        assertEquals("待核实", current.status)
        val checked = restored.accept(proposal(current.copy(status = "供应"), "核实供应"))
        assertEquals(setOf("a", "other"), checked.recommended())
        val newRequest = proposal(fresh, "新增").copy(at = restored.changes.first().reviewed + 1)
        assertEquals(setOf("a", "other", fresh.id), checked.accept(newRequest).recommended())
    }

    @Test fun replayOfPreviouslyAcceptedInsertionDoesNotReopenAWindow() {
        val closed = group.accept(proposal(dish, "窗口关闭"))
        val legacy = proposal(fresh, "新增").copy(result = "已采纳")
        val restored = closed.copy(changes = listOf(legacy) + closed.changes)
        assertEquals(setOf("other"), restored.recommended())
        val reopened = restored.accept(proposal(restored.entries(base).first(), "窗口复业"))
        assertEquals(setOf("other"), reopened.recommended())
        assertEquals("待核实", reopened.entries(base).single { it.id == fresh.id }.status)
    }

    @Test fun ambiguousWindowCannotTriggerBulkChanges() {
        for (label in listOf("", "  ", "一楼", "3-4窗口", "8号、9号窗口", "01/02", "3，4")) {
            val ambiguous = dish.copy(stall = label)
            val menu = listOf(ambiguous, ambiguous.copy(id = "b"))
            val blocked = group.accept(proposal(ambiguous, "窗口关闭"), menu)
            assertEquals("版本冲突", blocked.changes.first().result)
            assertEquals(menu, blocked.entries(menu))
            val paused = group.accept(proposal(ambiguous.copy(status = "暂停供应"), "暂停供应"), menu)
            assertEquals(listOf("暂停供应", "供应"), paused.entries(menu).map { it.status })
        }
    }
}
