package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class CourseMenuTest {
    private val scope=MealScope("粤海","2026-12-23","午餐")
    private val cfg=obj("server_time" to 100L,"utcOffset" to 480)
    private fun dish(n:Int=1,cents:Int=950)=obj(
        "id" to "00000000-0000-4000-8000-00000000000$n","revision" to 1,
        "name" to "三丝汤面","place" to "一食堂","spec" to "单份","kind" to "校内",
        "source" to "菜单","campus" to scope.campus,"period" to scope.period,"checked" to scope.day,
        "status" to "供应","supplyState" to "course","supplySource" to "课程参考",
        "priceCents" to cents,"price" to cents/100.0,"verifiedAt" to 0,"expiresAt" to 200,
        "tags" to listOf("清淡"),"ingredientState" to "unknown","knownFree" to emptyList<String>())

    @Test fun courseQuerySurvivesThePublicGateway(){
        assertEquals("/v2/selection?cbMenu=course-v1",CloudApi.menuPath("/v2/selection",true))
        assertEquals("/v2/offers/a?day=1&cbMenu=course-v1",CloudApi.menuPath("/v2/offers/a?day=1",true))
        assertEquals("/v2/selection",CloudApi.menuPath("/v2/selection",false))
    }

    @Test fun missingWindowsStillAllowAPlaceComparison(){
        val a=dish().put("placeId","p1")
        val b=dish(2).put("placeId","p2")
        assertEquals("不同餐厅",compareLocation(a,b))
        assertEquals("同一餐厅",compareLocation(a,b.put("placeId","p1")))
        assertEquals("同一窗口",compareLocation(a.put("windowId","w"),b.put("windowId","w")))
        assertEquals("不同窗口",compareLocation(a,b.put("windowId","w2")))
    }

    @Test fun courseQuoteWorksWithoutInventingAVerificationTime(){
        val row=dish()
        val b=Bites().apply{f=scope;cfg=this@CourseMenuTest.cfg}
        checkOffer(row,scope,true)
        assertTrue(row.active(b))
        assertEquals("午餐 · 课程参考",row.sourceStamp(b))
        assertTrue(validDifference(listOf(row,dish(2,1050)),-100,100))
        assertFalse(validDifference(listOf(row,dish(2,1050)),-100,200))
        val owner=obj("uid" to "one","revision" to 3)
        val draft=MealDraft("one",3,scope,row,null)
        val snapshot=Snapshot(cfg,scope,owner,obj("items" to listOf(row)),emptyList())
        assertEquals(row.id(),draft.restore(snapshot)?.id)
        b.cfg=obj("server_time" to 200)
        assertFalse(row.active(b))
        assertNull(draft.restore(snapshot.copy(cfg=b.cfg)))
    }

    @Test fun aiRowsStillObeyTheExactBudgetAndExplicitAvoids(){
        pins.forEach{cfg.put(it,1)}
        val initial=scope.copy(light=true).withLimit(1500)
        val responseScope=aiToolScope(initial,cfg).apply{remove("budget");put("budgetCents",1500)}
        val result=obj("version" to 1,"tools" to listOf("search_meals","show_results"),
            "scope" to responseScope,"items" to listOf(dish()))
        assertEquals(950,aiToolResult(result,initial,cfg,1500).items.single().i("priceCents"))
        assertThrows(IllegalArgumentException::class.java){
            aiToolResult(result,initial,cfg,1500,obj("avoids" to listOf("花生")))
        }
        result.put("items",A(listOf(dish(2,1501))))
        assertThrows(IllegalArgumentException::class.java){aiToolResult(result,initial,cfg,1500)}
    }

    @Test fun courseLabelsNeverOverrideOtherStatesOrAssertIngredientSafety(){
        for((key,value) in listOf("supplyState" to "verified","supplyState" to "pending",
            "supplyState" to "expired","status" to "售罄","price" to 9.49,"kind" to "周边",
            "checked" to "2026-12-22","period" to "早餐","verifiedAt" to 100,
            "ingredientState" to "verified","supplySource" to "维护者复核",
            "knownFree" to A(listOf("花生")),"expiresAt" to 0)){
            assertThrows(CloudError::class.java){checkOffer(dish().put(key,value),scope,true)}
        }
        val verified=dish().put("supplyState","verified").put("supplySource","维护者复核")
            .put("verifiedAt",90)
        checkOffer(verified,scope,true)
        assertTrue(verified.sourceStamp(Bites().apply{f=scope;cfg=this@CourseMenuTest.cfg}).contains("核实"))
    }
}
