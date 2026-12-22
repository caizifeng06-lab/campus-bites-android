package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class JournalTimelineTest {
    @get:Rule val ui=createComposeRule()
    private val offer="11111111-0000-4000-8000-000000000001"
    private val today=LocalDate.parse("2026-12-21")
    private fun meal(id:String,day:String,amount:Int?)=obj(
        "id" to id,"day" to day,"period" to "晚餐","name" to "清汤面",
        "source" to "推荐","offer" to offer,"priceCents" to amount)

    @Test fun lastSevenDaysCountReceiptsOnceAndPreserveUnknownAmounts(){
        val result=recentMeals(listOf(
            meal("a","2026-12-21",949),meal("b","2026-12-15",951),
            meal("c","2026-12-16",null).put("offer","").put("source","手填"),
            meal("d","2026-12-14",950),meal("e","2026-12-22",950),meal("f","",950)),today)
        assertEquals(3,result.count)
        assertEquals(2,result.distinct)
        assertEquals(1,result.unpriced)
        assertEquals(1900L,result.fen)
        assertEquals("—",recentMeals(listOf(meal("g",today.toString(),null)),today).amount)
    }

    @Test fun onlyBoundMealsCanReopenOfferAndManualOnesCanStillBeEdited(){
        val b=Bites().apply {
            f=MealScope("粤海",today.toString(),"午餐")
            me=obj("meals" to listOf(meal("a",today.toString(),950),
                meal("b",today.minusDays(1).toString(),null).put("source","手填").put("name","手填米饭")))
            stack=listOf(Target(Route.Records))
        }
        ui.setContent { MealTheme { Journal(b) } }
        ui.onNodeWithText("用餐记录").assertIsDisplayed()
        ui.onNodeWithText("近 7 天 · 2 餐").assertIsDisplayed()
        ui.onNodeWithText("1 餐未填金额").assertIsDisplayed()
        ui.onNodeWithText("再选").assertHasClickAction().assertHeightIsAtLeast(48.dp)
        ui.onNodeWithText("手填米饭").performScrollTo().performClick()
        ui.onNodeWithText("编辑记录").assertHasClickAction()
        ui.onNodeWithText("返回列表").performScrollTo().performClick()
        ui.onNodeWithText("菜评").performScrollTo().performClick()
        ui.runOnIdle {
            assertEquals(Route.OfferReviews,b.route)
            assertEquals(offer,b.target.id)
            assertEquals("a",b.target.item?.s("meal"))
        }
    }
}
