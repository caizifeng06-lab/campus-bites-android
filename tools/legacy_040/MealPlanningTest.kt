package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate

class MealPlanningTest {
    private val day=LocalDate.parse("2026-12-21")
    private val meal=Meal(offer="01", name=demoMenu.first().name, day=day.toString(),period="午餐",
        action="以后少油",source="教学样例")
    private val conditions=Filters(budget=12, light=true, exclude=setOf("花生"), yesterday=true,
        preferred="01", chosen="01", skipped=listOf("02"), seen=setOf("04"))

    @Test fun switchMealsAndReturnWithSameRestrictionsAndNoStaleCards() {
        val dinner=conditions.switchPeriod("晚餐")
        assertEquals(conditions.copy(period="晚餐",preferred="",chosen="",skipped=emptyList(),seen=emptySet()),dinner)
        assertEquals(dinner.copy(period="午餐"), dinner.switchPeriod("午餐"))
        assertEquals(conditions,conditions.switchPeriod("午餐"))
    }

    @Test fun resetAndRolloverUseProfileAndRespectAllergens() {
        val p=Profile(place="荔天餐厅",campus="粤海",budget=19,avoids=setOf("牛肉"))
        val f=conditions.switchPeriod("晚餐").forNextDay(p)
        assertEquals(Filters(place=p.place,budget=19,exclude=setOf("花生"),demo=false),f)
        assertEquals(f.copy(exclude=emptySet()),p.mealDefaults())
        assertEquals(Filters(),Profile().mealDefaults())
        assertTrue(f.description(p).contains("长期避开牛肉"))
        assertTrue(f.description(p).contains("本餐避开花生"))
        assertEquals(15, conditions.forNextDay(Profile()).budget)
    }

    @Test fun trialAndSavedTopUseExactlyTheirOwnDisplayedFilters() {
        val person=Personal()
        val keep=mealPreview(demoMenu,conditions,person,day,meal,null,true)
        assertEquals("01",keep.before?.item?.id)
        assertEquals("01",keep.after?.item?.id)
        assertEquals("02",keep.savedTop?.item?.id)
        assertEquals(setOf("花生"),keep.savedFilters?.exclude)
        val release=mealPreview(demoMenu,conditions,person,day,meal,null,false)
        assertEquals("04",release.savedTop?.item?.id)
        assertEquals(Filters(),release.savedFilters)
        for(preview in listOf(keep,release)) {
            assertEquals(rank(demoMenu,preview.savedFilters!!,person.put(meal),day).top.first(),preview.savedTop)
        }
    }

    @Test fun recordingOrRevokingCannotChangePersistentAvoidances() {
        for(p in listOf(Profile(), Profile(place="一食堂",budget=20,avoids=setOf("鸡蛋")))) {
            val old=Personal(profile=p).put(meal)
            val recordOnly=meal.copy(action="")
            val after=old.put(recordOnly)
            assertFalse(after.lessOil)
            assertEquals(p,after.profile)
            val revoke=mealPreview(demoMenu,conditions,old,day,recordOnly,meal,false)
            assertNull(revoke.savedFilters)
            if("鸡蛋" in p.avoids) assertNull(revoke.after)
            assertEquals(p,old.profile)
        }
    }

    @Test fun historicalOrManualRecordsDoNotCloseTheSelectedMeal() {
        assertTrue(conditions.finishesMeal(meal,null,day))
        assertFalse(conditions.finishesMeal(meal,meal,day))
        assertFalse(conditions.finishesMeal(meal.copy(period="晚餐"),null,day))
        assertFalse(conditions.finishesMeal(meal.copy(day=day.minusDays(1).toString()),null,day))
        assertFalse(Filters().finishesMeal(meal.copy(offer=""),null,day))
    }

    @Test fun reportsCountConfirmedEntriesNotFavoritesAndUpdateOnCorrection() {
        val a=meal.copy(action="",rating="喜欢",note="太油")
        val b=a.copy(id="b",day=day.minusDays(6).toString(),rating="一般",note="")
        val c=b.copy(id="c",day=day.minusDays(7).toString(),source="手动录入",offer="")
        val d=c.copy(id="d",day="?")
        val personal=Personal(meals=listOf(a,b,c,d),favorites=setOf("03"))
        val rows=reportEntries(personal.meals,demoMenu)
        assertEquals(4,rows.inRange(day,ReportRange.All).size)
        assertEquals(1,rows.inRange(day,ReportRange.Undated).size)
        assertEquals(3,rows.inRange(day,ReportRange.Month).size)
        val week=rows.inRange(day,ReportRange.Week)
        assertEquals(2,week.size)
        assertEquals(1,week.count { it.liked })
        assertEquals(2,week.byGroup(ReportGroup.Name).single().value.size)
        assertEquals(setOf("饭类","未分类"),rows.byGroup(ReportGroup.Category).map{it.key}.toSet())
        assertEquals(setOf("太油","未填原因"),rows.byGroup(ReportGroup.Reason).map{it.key}.toSet())
        assertEquals(2,rows.byGroup(ReportGroup.Source).size)
        assertEquals(a,week.inRange(day,ReportRange.Selected,day).single().record)
        val edited=personal.put(a.copy(rating="一般"))
        assertEquals(0,reportEntries(edited.meals,demoMenu).count { it.liked })
        assertTrue(reportEntries(edited.meals.filterNot { it.id==a.id },demoMenu)
            .inRange(day,ReportRange.Selected,day).isEmpty())
        assertEquals(Profile(),personal.profile)
    }
}
