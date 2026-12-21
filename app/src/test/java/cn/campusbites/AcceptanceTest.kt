package cn.campusbites

import org.junit.Assert.*
import org.junit.Test

class AcceptanceTest {
    private val d = Dish("a", "示例", "03", 15, true, false)
    private val q = Request()
    private fun result(r: Request, data: List<Dish> = sample) = select(data, r).map { it.id }

    @Test fun W01() = assertFalse(eligible(d.copy(verified=false), q))
    @Test fun W02() = assertFalse(eligible(d.copy(available=false), q))
    @Test fun W03() = assertFalse(eligible(d, q.copy(skipped=setOf("a"))))
    @Test fun W04() = assertFalse(eligible(d.copy(price=null), q))
    @Test fun W05() = assertFalse(eligible(d.copy(price=16), q))
    @Test fun W06() = assertTrue(eligible(d, q))
    @Test fun W07() = assertFalse(eligible(d.copy(light=false), q.copy(lightOnly=true)))
    @Test fun W08() = assertTrue(eligible(d, q.copy(lightOnly=true)))
    @Test fun W09() = assertFalse(eligible(d.copy(peanut=null), q.copy(avoidPeanut=true)))
    @Test fun W10() = assertTrue(eligible(d, q.copy(avoidPeanut=true)))

    @Test fun B01() = assertEquals(listOf("02", "05"), result(q, sample.filter { it.price in 14..16 }))
    @Test fun B02() = assertEquals(listOf("01","02","05"), result(q.copy(avoidPeanut=true)))
    @Test fun B03() = assertEquals(listOf("02","03","04"), result(q.copy(skipped=setOf("01"), nearStall="03")))
    @Test fun B04() = assertEquals(listOf("02"), result(Request(15,true,true,setOf("01"),"03")))
    @Test fun B05() = assertTrue(result(Request(15,true,true,setOf("01","02"),"03")).isEmpty())
    @Test fun B06() = assertTrue(result(q, listOf(d.copy(price=null),d.copy(verified=false),d.copy(available=false))).isEmpty())
}
