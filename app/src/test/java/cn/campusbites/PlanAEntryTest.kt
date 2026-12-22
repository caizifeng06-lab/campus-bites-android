package cn.campusbites

import androidx.compose.ui.graphics.Color
import org.junit.Assert.*
import org.junit.Test

class PlanAEntryTest {
    @Test fun demonstrationLabelsDoNotLookLikeLiveSupply(){
        assertTrue("隔离演示 · 非实际在售".originText().contains("演示"))
        assertTrue("隔离演示 · 虚构价格与配料".originText().contains("演示"))
        assertTrue("一食堂·演示".placeText().contains("演示"))
        assertEquals("一食堂","一食堂".placeText())
        assertEquals("窗口现场","窗口现场".originText())
    }
    @Test fun navigationAndPaletteMatchCurrentDecision(){
        assertEquals(listOf(Route.Home,Route.Discover,Route.Ai,Route.Records,Route.Mine),tabs)
        assertEquals(Color(0xFFCE371B),Jade)
        assertEquals(Color(0xFF251E1A),Ink)
        assertEquals(Color(0xFF73665D),Muted)
        assertEquals(Color(0xFFFFF0E6),Mint)
    }
}
