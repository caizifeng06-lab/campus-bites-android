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
class PrivateDraftTest {
    @get:Rule val ui=createComposeRule()
    private fun open():Bites{
        val b=Bites()
        b.gate=Gate.App
        b.cfg=obj("catalog_version" to 1,"config_version" to 1,"media_version" to 1,
            "ratings" to listOf("喜欢","一般"),"notes" to listOf("太油"),
            "actions" to listOf("仅记录","只避开这道菜","以后少油"))
        b.f=MealScope("甲","2026-12-21","午餐")
        b.me=obj("uid" to "one","revision" to 4)
        b.stack=listOf(Target(Route.Home),Target(Route.Manual))
        ui.setContent{MealTheme{if(b.gate==Gate.App && !b.failed)Journal(b)}}
        ui.onAllNodes(hasSetTextAction())[0].performTextInput("试验午餐")
        ui.onNodeWithText("太油").performScrollTo().performClick()
        ui.runOnIdle{b.failed=true}
        ui.waitForIdle()
        return b
    }
    @Test fun reloadKeepsOnlyThisPersonsUnsavedInput(){
        val b=open()
        ui.runOnIdle{b.failed=false}
        ui.onNodeWithText("试验午餐").assertExists()
        ui.onNodeWithText("太油").assertIsSelected()
        ui.onNodeWithText("核对这餐").assertDoesNotExist()
    }
    @Test fun restoringAChangedMealOrOfferWouldOverrideAnotherDevice(){
        val f=MealScope("甲","2026-12-21","午餐")
        val current=obj("uid" to "one","revision" to 4)
        val row=obj("id" to "old","name" to "午餐")
        val bill=MealDraft("one",4,f,null,row)
        fun snapshot(person:J,meal:MealScope=f,dish:J?=null)=
            Snapshot(obj("server_time" to 10),meal,person,J(),emptyList(),dish)
        assertNull(bill.restore(snapshot(current)))
        current.put("meals",A(listOf(row)))
        assertEquals(Target(Route.Records,id="old"),bill.restore(snapshot(current)))
        assertNull(bill.restore(snapshot(current,f.copy(day="2026-12-22"))))
        assertNull(bill.restore(snapshot(J(current.toString()).put("uid","other"))))
        assertNull(bill.restore(snapshot(J(current.toString()).put("revision",5))))
        val offer=obj("id" to "dish","priceCents" to 1100,"revision" to 5,"status" to "供应",
            "supplyState" to "verified","expiresAt" to 12)
        val draft=MealDraft("one",4,f,offer,null)
        assertNull(draft.restore(snapshot(current)))
        assertEquals(Route.Eat,draft.restore(snapshot(current,dish=offer))?.route)
        for((key,value) in mapOf("priceCents" to 1200,"revision" to 6,"status" to "售罄","expiresAt" to 10))
            assertNull(draft.restore(snapshot(current,dish=J(offer.toString()).put(key,value))))
    }

    @Test fun logoutCannotLeakAnEditorToAnotherSession(){
        val b=open()
        ui.runOnIdle{
            val old=b.cfg
            b.logout()
            b.gate=Gate.App
            b.cfg=old
            b.me=obj("uid" to "two","revision" to 4)
            b.f=MealScope("甲","2026-12-21","午餐")
            b.stack=listOf(Target(Route.Home),Target(Route.Manual))
        }
        ui.onNodeWithText("试验午餐").assertDoesNotExist()
        ui.onNodeWithText("太油").assertIsNotSelected()
    }
}
