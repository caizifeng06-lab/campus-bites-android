package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate
import java.util.UUID

class ServingTest {
    private val day=LocalDate.of(2026,12,21)
    private val key=ServingKey("粤海",day.toString(),"午餐")
    private val rows=demoMenu.take(4).mapIndexed { i,o->
        o.copy(id=UUID.nameUUIDFromBytes(o.name.toByteArray()).toString(),kind="校内",art=-1,
            revision=i+1,period=key.period,checked=key.day,verifiedAt=day.atTime(11,5).atZone(campusZone).toEpochSecond())
    }
    private val snapshot=Serving(4,"粤海",key.day,"午餐",rows)
    private val filters=Filters(demo=false,light=true,exclude=setOf("花生"))
    private fun results(f:Filters=filters,items:List<Offer> = rows)=rank(items,f,Personal(),day).results.map { it.item }

    @Test fun incompleteGetRestartsAndHasABound() {
        var calls=0
        val text=retryPublicRead {
            when(++calls) {
                1 -> throw java.net.ProtocolException("short body")
                2 -> throw java.io.EOFException()
                else -> "complete"
            }
        }
        assertEquals("complete",text)
        assertEquals(3,calls)
        calls=0
        assertThrows(java.net.ProtocolException::class.java) {
            retryPublicRead { calls++; throw java.net.ProtocolException() }
        }
        assertEquals(3,calls)
        calls=0
        assertThrows(IllegalStateException::class.java) {
            retryPublicRead { calls++; error("HTTP 401") }
        }
        assertEquals(1,calls)
    }

    @Test fun dayCampusMealAndSourceMustMatch() {
        assertEquals(snapshot,snapshot.validate(key))
        assertTrue(key.path().contains("2026-12-21"))
        for(invalid in listOf(snapshot.copy(campus="丽湖"),snapshot.copy(period="晚餐"),snapshot.copy(version=-1),
            snapshot.copy(items=emptyList()),snapshot.copy(items=rows+rows),
            snapshot.copy(items=listOf(rows.first().copy(verifiedAt=1))),
            snapshot.copy(items=listOf(rows.first().copy(knownFree=setOf("未知")))),
            snapshot.copy(items=listOf(rows.first().copy(url="http://host.example"))))) {
            assertThrows(IllegalArgumentException::class.java) { invalid.validate(key) }
        }
    }

    @Test fun serverReplacesOnlyThisCampusWithoutAdmittingUnverifiedOffers() {
        val other=rows.first().copy(id="other",campus="丽湖")
        val nearby=rows.first().copy(id="near",kind="周边")
        val menu=snapshot.merged(demoMenu+other+nearby+rows.map { it.copy(price=2.0) })
        assertEquals(13,menu.size)
        assertTrue(menu.containsAll(demoMenu+other+nearby))
        assertEquals(rows.take(2),results(items=menu))
        assertEquals(emptyList<Offer>(), results(filters.copy(period="晚餐")))
        assertTrue(rank(menu,filters,Personal(),day.plusDays(1)).top.isEmpty())
        assertTrue(results(items=rows.map { it.copy(status="待核实") }).isEmpty())
    }

    @Test fun skipPriceAndIngredientRulesUseOneRevision() {
        val skipped=filters.copy(skipped=listOf(rows.first().id))
        assertEquals(rows[1],results(skipped).single())
        assertTrue(results(skipped.copy(budget=12)).isEmpty())
        assertEquals(rows[0],results(filters.copy(budget=12)).single())
        val updated=rows.map { it.copy(price=16.0,revision=6) }
        assertTrue(results(items=updated).isEmpty())
        assertTrue(results(items=rows.map { it.copy(knownFree=emptySet()) }).isEmpty())
        assertTrue(results(items=rows.map { it.copy(status="窗口关闭") }).isEmpty())
        assertEquals(rows[0].id,updated[0].id)
    }
}
