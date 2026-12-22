package cn.campusbites

import org.junit.Assert.*
import org.junit.Test

class ExploreScopeTest {
    @Test fun switchKeepsRestrictionsAndUndoesExploration(){
        val base=MealScope("粤海","2026-12-21","午餐",12,strict=true,exclude=setOf("花生"),
            skipped=listOf("skipped"),yesterdayPlace=true,avoidCategories=setOf("面食"))
        val draft=base.exploring(true,"家常","source")
        assertTrue(draft.explore)
        assertEquals("家常",draft.lockTag)
        assertEquals(base,draft.exploring(false))
        assertFalse(draft.enter("粤海","2026-12-22","午餐").explore)
        assertEquals(setOf("花生"),draft.enter("粤海","2026-12-22","午餐").exclude)
    }
}
