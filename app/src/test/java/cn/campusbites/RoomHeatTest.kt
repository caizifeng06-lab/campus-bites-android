package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w390dp-h844dp-xxhdpi")
class RoomHeatTest {
    @get:Rule val ui=createComposeRule()

    @Test fun validRoomCodeOrMatchingApplicationLinkOnly(){
        val code="Y7B6M4AX"
        assertEquals(code,roomCode(" y7b6m4ax "))
        assertEquals(code,roomCode("campusbites://open/rooms/"+code))
        listOf("12345678","Y7B6M4A","Y7B6M4AX/","https://example.org/"+code,
            "campusbites://open/lists/"+code,"Y7B6M4AX?uid=abc").forEach{assertNull(roomCode(it))}
    }

    @Test fun previewOnlyCarriesMyConstraintsJoinOnlyUsesPlaceIds(){
        val scope=MealScope(campus="粤海",day="2026-12-21",period="午餐",budget=13,
            strict=true,exclude=setOf("花生"),skipped=listOf("skip"),previous="skip",action="replace",
            avoidCategories=setOf("面食"),yesterdayPlace=true,softLikes=setOf("家常"))
        val cfg=obj("catalog_version" to 4,"media_version" to 7,"config_version" to 2)
        val personal=roomContext(scope,cfg)
        assertEquals("rank",personal.s("action"))
        assertFalse(personal.has("previous"))
        assertEquals(listOf("面食"),personal.strings("avoidCategories"))
        assertTrue(personal.getBoolean("yesterdayPlace"))
        assertTrue(personal.getBoolean("strict"))
        assertEquals(listOf("花生"),personal.strings("exclude"))
        assertEquals(listOf("skip"),personal.strings("skipped"))
        assertEquals(4,personal.i("catalog_version"))
        val preview=obj("ticket" to "private-ticket","items" to listOf("不能发给别人"))
        val request=roomParticipation(preview,setOf("b","a"))
        assertEquals(2,request.length())
        assertEquals("private-ticket",request.s("ticket"))
        assertEquals(listOf("a","b"),request.strings("placeIds"))
        assertFalse(request.toString().contains("不能发给别人"))
        assertFalse(request.toString().contains("花生"))
    }

    @Test fun checkCurrentMealBeforeResumingVotingOrSelectingFood(){
        val cfg=obj("catalog_version" to 4,"media_version" to 7,"config_version" to 2)
        val scope=MealScope(campus="粤海",day="2026-12-21",period="午餐",
            exclude=setOf("花生"),light=true,previous="old",action="replace").withLimit(1199)
        for(op in listOf("resume","poll","propose","confirm")){
            val request=roomRequest(op,J(),scope,cfg)
            val current=request.getJSONObject("context")
            assertEquals(1199,current.i("budgetCents"))
            assertFalse(current.has("budget"))
            assertEquals(listOf("花生"),current.strings("exclude"))
            assertTrue(current.getBoolean("light"))
            assertEquals("rank",current.s("action"))
            assertFalse(current.has("previous"))
            assertEquals(4,current.i("catalog_version"))
        }
        for(op in listOf("create","join","update","leave","cancel","reject"))
            assertFalse(roomRequest(op,J(),scope,cfg).has("context"))
    }

    @Test fun suppressedMissingOrMalformedCountsNeverAppearAsZero(){
        for (count in listOf(null,0,1,4,-1,5.4,"7",true))
            assertEquals("样本不足",heatText(count,5))
        assertEquals("5 人 · 有记录",heatText(5,5))
        assertEquals("10 人 · 较多",heatText(10,5))
        assertEquals("20 人 · 更多",heatText(20,5))
        assertEquals("样本不足",heatText(4,1))
    }

    @Test fun twoTextChannelsStayDistinctAtLargeScale(){
        ui.setContent {
            MealTheme {
                CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density,1.6f)){
                    Column(Modifier.width(310.dp)){
                        WindowHeat(obj("stall" to "03 号窗口","views24h" to 12,"consentedToday" to J.NULL),5)
                    }
                }
            }
        }
        ui.onNodeWithText("03 号窗口").assertIsDisplayed()
        ui.onNodeWithText("浏览 · 12 人 · 较多").assertIsDisplayed()
        ui.onNodeWithText("吃过 · 样本不足").assertIsDisplayed()
        ui.onNodeWithText("0 人",substring=true).assertDoesNotExist()
    }
}
