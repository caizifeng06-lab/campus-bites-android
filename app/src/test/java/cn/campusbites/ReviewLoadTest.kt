package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class ReviewLoadTest {
    @get:Rule val ui=createComposeRule()

    @Test fun offer()=loading(Route.OfferReviews)
    @Test fun place()=loading(Route.PlaceReviews)
    @Test fun mine()=loading(Route.MyReviews)
    @Test fun queue()=loading(Route.RatingQueue)

    private fun loading(dest:Route) {
        val state=Bites().apply {
            stack=listOf(Target(dest,id="00000000-0000-4000-8000-000000000001"))
            f=MealScope(campus="粤海")
            me=obj("role" to if(dest==Route.RatingQueue)"maintainer" else "student",
                "scopes" to listOf("粤海"))
            // Freeze the waiting state without issuing any network calls.
            busy=true
        }
        ui.setContent {
            MealTheme {
                when(dest){
                    Route.RatingQueue -> RatingQueue(state)
                    Route.MyReviews -> MyReviews(state)
                    else -> PublicReviews(state)
                }
            }
        }
        ui.onNodeWithText("刷新评价").assertIsNotEnabled()
        ui.onNodeWithText("正在加载评价…").assertIsDisplayed()
        ui.onNodeWithText("暂无评价").assertDoesNotExist()
        ui.onNodeWithText("暂无待处理评价").assertDoesNotExist()
        ui.runOnIdle { state.error="无法连接，请检查网络后重试"; state.busy=false }
        ui.onNodeWithText("正在加载评价…").assertDoesNotExist()
        ui.onNodeWithText("刷新评价").assertIsEnabled().assertHasClickAction()
    }
}
