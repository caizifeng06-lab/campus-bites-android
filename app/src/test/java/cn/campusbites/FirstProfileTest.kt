package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class FirstProfileTest {
    @get:Rule val ui=createComposeRule()
    private val cfg=obj("campuses" to listOf("甲","乙"),"budgets" to listOf(12,15,20),
        "placesByCampus" to obj("甲" to listOf("第一食堂")),"tastes" to listOf("清淡","香辣"),
        "spice" to listOf("不辣","爱辣"),"tags" to listOf("不辣"),"allergens" to listOf("花生"))
    @Test fun skipWritesOnlyThatDecision(){
        val sent=mutableListOf<J>()
        ui.setContent { MealTheme { FirstProfile(cfg,false,"",null){sent+=it} } }
        ui.onNodeWithText("按我的口味选餐").assertIsDisplayed()
        ui.onNodeWithText("香辣").performClick()
        ui.onNodeWithText("跳过").performClick()
        assertEquals(1,sent.single().length())
        assertEquals("skipped",sent.single().s("onboardingState"))
    }
    @Test fun explicitPreferencesAndStrictExclusionAreDifferentFields(){
        val sent=mutableListOf<J>()
        ui.setContent { MealTheme { FirstProfile(cfg,false,"",null){sent+=it} } }
        for(label in listOf("甲","15 元","清淡","少吃辣","完全不吃辣","选择忌口","花生"))
            ui.onNodeWithText(label).performScrollTo().performClick()
        ui.onNodeWithText("按我的口味选餐").assertIsDisplayed().performClick()
        val data=sent.single()
        assertEquals("completed",data.s("onboardingState"))
        assertEquals(15,data.i("budget"))
        assertEquals("甲",data.s("campus"))
        assertEquals(listOf("清淡"),data.strings("likes"))
        assertEquals(listOf("花生"),data.strings("avoids"))
        assertTrue(data.getBoolean("strictNoSpice"))
        assertEquals("",data.s("spice"))
    }
}
