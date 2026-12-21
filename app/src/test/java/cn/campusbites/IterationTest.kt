package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate

class IterationTest {
    private val date=LocalDate.parse("2026-12-21")
    private val f=Filters()
    private val person=Personal()
    private val campus=demoMenu[0].copy(kind="校内",period="午餐",checked=date.toString(),price=12.01)
    private val confirmed=f.copy(demo=false)
    private val first=Meal(offer="01",name=demoMenu[0].name,day=date.toString(),period="午餐")
    private fun sampleRank(q:Filters=f,p:Personal=person)=rank(demoMenu,q,p,date)
    private fun review(d:Directory,c:Change,ok:Boolean=true,base:List<Offer> = listOf(campus)) =
        d.copy(changes=listOf(c)+d.changes).review(c.id,ok,"manager","现场复核",base)
    private val dir=Directory(members=setOf("manager"))
    private fun change(o:Offer,op:String="价格变更")=Change(o,op,"窗口公告","学生")

    @Test fun publishedMenusExpireByMealAndDay() {
        val list=listOf(campus)
        assertEquals(1,rank(list,confirmed,person,date).results.size)
        assertTrue(rank(list,confirmed.copy(period="晚餐"),person,date).results.isEmpty())
        assertTrue(rank(list,confirmed,person,date.plusDays(1)).results.isEmpty())
        assertTrue(rank(list,confirmed,person,date.minusDays(1)).results.isEmpty())
    }
    @Test fun oldQuotesAndUnknownAvailabilityAreNotStock() {
        val list=listOf(campus.copy(status="待核实"),campus.copy(status="关闭"),campus.copy(price=null),campus.copy(kind="周边"))
        assertTrue(rank(list,confirmed,person,date).results.isEmpty())
    }
    @Test fun centsAreNotRoundedDownToYuan(){
        val r=rank(listOf(campus),confirmed.copy(budget=12),person,date)
        assertTrue(r.top.isEmpty());assertEquals(12.01,r.nextPrice!!,0.001)
    }
    @Test fun yesterdayUsesActualMealsAndNoSelections() {
        val eaten=first.copy(day=date.minusDays(1).toString())
        val q=f.copy(yesterday=true)
        assertFalse(sampleRank(q,person.put(eaten)).results.any{it.item.id=="01"})
        assertFalse(sampleRank(q,person.put(eaten.copy(offer=""))).results.any{it.item.id=="01"})
        assertEquals("01",sampleRank(q,person.copy(history=listOf(History(eaten.day,"午餐",listOf("01"),"01")))).top[0].item.id)
    }
    @Test fun yesterdayMatchesAcrossWindowsButRespectsSpecifications() {
        val lunch=first.copy(day=date.minusDays(1).toString())
        val a=demoMenu.first().copy(spec="大份")
        val b=a.copy(id="b",stall="另一个窗口",price=11.0)
        val c=b.copy(id="c",spec="小份")
        val d=b.copy(id="d",category="甜品")
        fun remaining(p:Personal)=rank(listOf(a,b,c,d),f.copy(yesterday=true),p,date).results.map{it.item.id}.toSet()
        assertEquals(setOf("c","d"),remaining(person.put(lunch)))
        assertEquals(setOf("c"),remaining(person.put(lunch.copy(offer="",name=a.name+"（大份）"))))
        assertTrue(remaining(person.put(lunch.copy(offer=""))).isEmpty())
        assertEquals(4,remaining(person.put(lunch.copy(day=date.minusDays(2).toString()))).size)
        assertEquals(4,remaining(person.put(lunch).copy(meals=emptyList())).size)
    }
    @Test fun hardRulesBeforePreference() {
        val p=person.copy(profile=Profile(avoids=setOf("花生"),likes=setOf("香辣")),favorites=setOf("03","04"))
        assertEquals(listOf("01","02","05"),sampleRank(f,p).top.map{it.item.id})
    }
    @Test fun skipBudgetAndUndo() {
        val filter=f.copy(light=true,exclude=setOf("花生"),skipped=listOf("01"))
        assertEquals("02",sampleRank(filter).top.single().item.id)
        val empty=sampleRank(filter.copy(budget=12))
        assertTrue(empty.top.isEmpty());assertEquals(14.0,empty.nextPrice!!,0.0)
        assertEquals("01",sampleRank(filter.copy(budget=12,skipped=emptyList())).top.single().item.id)
    }
    @Test fun fallbackRespectsSameWindowThenPriceBeforePoints(){
        val r=sampleRank(f.copy(skipped=listOf("01")),person.copy(favorites=setOf("04")))
        assertEquals(listOf("02","03","04"),r.top.map{it.item.id})
        assertFalse(campus.copy(stall="").sameWindow(campus.copy(stall="")))
    }
    @Test fun journalOnlyDoesNotTrainPreferences(){
        val base=person.put(first)
        val feedback=base.put(first.copy(rating="不喜欢",note="太油",comment="临时记录"))
        assertEquals(sampleRank(p=base),sampleRank(p=feedback))
    }
    @Test fun feedbackOnlyAppliesAfterConfirmation() {
        val m=first.copy(note="太油")
        val a=person.put(m).put(m.copy(id="again"))
        assertFalse(a.lessOil)
        val b=a.put(m.copy(action="以后少油"))
        assertTrue(b.lessOil)
        assertTrue("少油" in sampleRank(p=b).top.first().item.tags)
        val c=b.copy(profile=Profile(likes=setOf("家常"))).put(m)
        assertFalse(c.lessOil);assertTrue("家常" in c.profile.likes)
    }
    @Test fun mealDeleteRecomputesAvoidance(){
        val p=person.put(first.copy(action="只避开这道菜"))
        assertTrue(sampleRank(p=p).results.none{it.item.id=="01"})
        assertEquals("01",sampleRank(p=p.copy(meals=emptyList())).top.first().item.id)
    }
    @Test fun nextBatchDoesNotRepeat() {
        val one=sampleRank().top.map { it.item.id }.toSet()
        assertEquals(3,one.size)
        val two=sampleRank(f.copy(seen=one)).top
        assertEquals(2,two.size);assertTrue(two.none {it.item.id in one})
    }
    @Test fun unreviewedReportHasNoImpactAndStudentsCannotPublish(){
        val c=change(campus.copy(price=8.0))
        val d=dir.copy(changes=listOf(c))
        assertEquals(campus,d.entries(listOf(campus)).single())
        assertThrows(IllegalArgumentException::class.java){d.review(c.id,true,"student","ok",listOf(campus))}
        assertEquals(campus,d.review(c.id,false,"manager","缺证据",listOf(campus)).entries(listOf(campus)).single())
    }
    @Test fun conflictKeepsMostRecentApprovedValue(){
        val firstReview=review(dir,change(campus.copy(price=8.0)))
        val second=review(firstReview,change(campus.copy(price=9.0)))
        assertEquals("版本冲突",second.changes.first().result)
        val current=second.entries(listOf(campus)).single()
        assertEquals(8.0,current.price!!,0.0)
        assertEquals(campus,firstReview.changes.single().old)
        assertEquals(8.0,rank(listOf(current),confirmed.copy(budget=8),person,date).top.single().item.price!!,0.0)
    }
    @Test fun anAmbiguousLocationIsNotAWindow(){
        for(label in listOf("一楼","三楼","盖浇饭8号、9号窗口","3-4窗口","教师窗口")){
            val a=campus.copy(stall=label)
            val b=a.copy(id="another")
            val base=listOf(a,b)
            val d=review(dir,change(a,"窗口关闭"),base=base)
            assertEquals("供应",d.entries(base).last().status)
            val swap=rank(base,confirmed.copy(skipped=listOf(a.id)),person,date)
            assertEquals("窗口待核实",swap.top.single().reasons.first())
        }
    }
    @Test fun reopeningDoesNotAutoRestock() {
        val base=listOf(campus,campus.copy(id="b"),campus.copy(id="c",stall="09"))
        val closed=review(dir,change(campus,"窗口关闭"),base=base)
        assertEquals(listOf("c"),rank(closed.entries(base),confirmed,person,date).top.map{it.item.id})
        val open=review(closed,change(closed.entries(base).first(),"窗口复业"),base=base)
        assertEquals("待核实",open.entries(base).first().status)
        assertEquals(listOf("c"),rank(open.entries(base),confirmed,person,date).top.map{it.item.id})
    }
}
