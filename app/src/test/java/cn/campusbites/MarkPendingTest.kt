package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Assert.assertSame
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class MarkPendingTest {
    @get:Rule val ui=createComposeRule()

    @Test fun unresolvedRemovalCannotBeSubmittedAgain() = checkMark(Route.Favorite,true)
    @Test fun unresolvedBlockCannotBeSubmittedAgain() = checkMark(Route.Block,false)
    private fun checkMark(route:Route,removing:Boolean) {
        val offer=obj("id" to "sample","name" to "合成菜品","place" to "一食堂","priceCents" to 1200)
        val pending=Write("marks",obj("data" to obj("offer" to "sample","enabled" to !removing)),"",null)
        val vm=Bites().apply {
            gate=Gate.App
            stack=listOf(Target(Route.Home),Target(route,offer))
            me=if(removing)obj("favorites" to listOf("sample")) else J()
        }
        val label=if(removing)"确认取消收藏" else "确认避雷"
        ui.setContent { MealTheme { Content(vm) } }
        ui.onNodeWithText(label).assertIsEnabled()
        ui.runOnIdle { vm.busy=true }
        ui.onNodeWithText(label).assertIsNotEnabled()
        ui.runOnIdle { vm.busy=false;vm.uncertain=pending }
        ui.onNodeWithText(label).assertIsNotEnabled()
        ui.onNodeWithText("返回").assertIsEnabled()
        ui.runOnIdle { assertSame(pending,vm.uncertain);vm.uncertain=null }
        ui.onNodeWithText(label).assertIsEnabled()
        ui.onNodeWithText("取消").assertIsEnabled()
    }
}
