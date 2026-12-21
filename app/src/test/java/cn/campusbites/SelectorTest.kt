package cn.campusbites

import org.junit.Assert.*
import org.junit.Test

class SelectorTest {
    private val dish = Dish("a", "鱼片饭", "02", 15, true, false)
    private fun ids(menu: List<Dish>, q: Request = Request()) = select(menu, q).map { it.id }

    @Test fun inclusiveBudget() {
        assertEquals(listOf("a"), ids(listOf(dish, dish.copy(id="b", price=16)), Request(budget=15)))
    }
    @Test fun staleOrMissingData() {
        assertTrue(ids(listOf(dish.copy(price=null), dish.copy(verified=false), dish.copy(available=false))).isEmpty())
    }
    @Test fun avoidPeanutsEvenWhenIngredientsUnknown() {
        assertEquals(listOf("a"), ids(listOf(dish, dish.copy(id="b", peanut=true),
            dish.copy(id="c", peanut=null)), Request(avoidPeanut=true)))
    }
    @Test fun soldOutFallbackRespectsAllConstraints() {
        val q = Request(15, true, true, setOf("a"), "02")
        val menu = listOf(dish, dish.copy(id="b",price=16), dish.copy(id="c",peanut=true),
            dish.copy(id="d",light=false), dish.copy(id="e",stall="03",price=10), dish.copy(id="f"))
        assertEquals(listOf("f","e"), ids(menu,q))
    }
    @Test fun noImplicitRelaxation() {
        assertTrue(ids(listOf(dish), Request(budget=12)).isEmpty())
    }
    @Test fun stableTopThree() {
        val menu = (1..6).map { dish.copy(id=it.toString()) }
        assertEquals(listOf("1","2","3"), ids(menu.reversed()))
    }
}
