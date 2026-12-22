package cn.campusbites

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.material3.Text
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.LocalSaveableStateRegistry
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "zh-rCN-w600dp-h840dp-xhdpi")
class EntryTest {
    @get:Rule val ui = createComposeRule()

    @Test fun welcomeHasThreeIndependentActionsWithoutTabs() {
        val visits = mutableListOf<String>()
        ui.setContent {
            MealTheme {
                assertNull(LocalSaveableStateRegistry.current)
                Welcome({ visits += "登录" }, { visits += "注册" }, { visits += "游客访问" })
            }
        }
        ui.onNodeWithText("选餐").assertDoesNotExist()
        val options = listOf("登录", "注册", "游客访问")
        options.forEach {
            ui.onNodeWithText(it).assertIsDisplayed().assertHeightIsAtLeast(48.dp).performClick()
        }
        ui.runOnIdle { assertEquals(options, visits) }
    }

    @Test fun credentialFocusErrorBusyAndReturn() {
        val busy = mutableStateOf(false)
        val alert = mutableStateOf("")
        val register = mutableStateOf(false)
        val sent = mutableListOf<String>()
        var back = false
        ui.setContent {
            MealTheme {
                AuthPage(register.value, "收藏", busy.value, alert.value, { back = true },
                    { register.value = !register.value }) { name, _ ->
                    sent += name
                    busy.value = true
                }
            }
        }
        ui.onNodeWithText("登录后继续收藏", substring = true).assertIsDisplayed()
        ui.onNodeWithText("登录").performClick()
        ui.onNodeWithText("请输入账号", substring = true).assertExists()
        val name = ui.onNodeWithTag("account")
        val password = ui.onNodeWithTag("password")
        name.performTextInput("student01")
        name.performImeAction()
        password.assertIsFocused().performTextInput("test-credentials")
        ui.onNodeWithContentDescription("显示密码").performClick()
        ui.onNodeWithContentDescription("隐藏密码").performClick()
        password.performImeAction()
        ui.onNodeWithTag("auth-submit").assertIsNotEnabled()
        ui.runOnIdle {
            assertEquals(listOf("student01"), sent)
            busy.value = false
            alert.value = "账号或密码错误"
        }
        ui.onNodeWithText("账号或密码错误").assertExists()
        name.assertTextContains("student01")
        ui.onNodeWithText("去注册", substring = true).performScrollTo().performClick()
        ui.onNodeWithText("注册").assertExists()
        password.assertTextContains("")
        ui.onNodeWithText("返回").performClick()
        ui.runOnIdle { assertEquals(true, back) }
    }

    @Test fun upgradeNeverDiscardsOnFirstTapOrCancel() {
        var discarded = 0
        var cancelled = 0
        ui.setContent { MealTheme { UpgradePage(3, "", { cancelled++ }, { discarded++ }) } }
        ui.onNodeWithText("确认清理").assertDoesNotExist()
        ui.onNodeWithText("取消").performClick()
        ui.runOnIdle { assertEquals(1, cancelled) }
        ui.onNodeWithText("放弃旧资料").performClick()
        ui.runOnIdle { assertEquals(0, discarded) }
        ui.onNodeWithText("取消").performClick()
        ui.onNodeWithText("放弃旧资料").performClick()
        ui.onNodeWithText("确认清理").performClick()
        ui.runOnIdle { assertEquals(1, discarded) }
    }

    @Test fun nineLayoutsShowGuestAndFiveTappableDestinations() {
        val size = mutableStateOf(320 to 1f)
        val inside = mutableStateOf(false)
        val selected = mutableStateOf(0)
        ui.setContent {
            val density = LocalDensity.current.density
            CompositionLocalProvider(LocalDensity provides Density(density, size.value.second)) {
                MealTheme {
                    Box(Modifier.requiredSize(size.value.first.dp, 620.dp)) {
                        if (inside.value) {
                            Destinations(selected.value, { selected.value = it }) { Text("公开内容") }
                        } else {
                            Welcome({}, {}, { inside.value = true })
                        }
                    }
                }
            }
        }
        for (width in listOf(320, 390, 600)) for (scale in listOf(1f, 1.3f, 2f)) {
            ui.runOnIdle {
                inside.value = false
                size.value = width to scale
            }
            ui.onNodeWithText("游客访问").assertIsDisplayed().performClick()
            ui.onNodeWithTag(if (width >= 600) "rail" else "bottom").assertIsDisplayed()
            listOf("选餐", "发现", "AI 选餐", "记录", "我的").forEachIndexed { i, label ->
                ui.onNodeWithText(label).assertIsDisplayed().assertHeightIsAtLeast(48.dp)
                    .assertWidthIsAtLeast(48.dp).performClick()
                ui.runOnIdle { assertEquals(i, selected.value) }
            }
        }
    }
}
