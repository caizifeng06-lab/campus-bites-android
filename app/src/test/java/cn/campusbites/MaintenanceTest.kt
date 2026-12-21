package cn.campusbites

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Rule
import org.junit.Test
import org.junit.Assert.*
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class MaintenanceTest {
    @get:Rule val ui=createComposeRule()
    private val entry=obj("id" to java.util.UUID.randomUUID().toString(),"operation" to "价格变更","proof" to "演练",
        "item" to obj("campus" to "粤海","id" to java.util.UUID.randomUUID().toString(),"price" to 11))
    private val receipt get()=J(entry.toString()).put("result","待审核")
    @Test fun lostReplyOnlyReadsTheOriginalId(){
        val paths=mutableListOf<String>()
        val found=resolveChange(entry,null){path,body->
            paths.add(path)
            if(body!=null)throw CloudError(0,"timeout")
            receipt
        }
        assertEquals(listOf("/v1/changes","/v1/changes/"+entry.id()),paths)
        assertEquals("待审核",found.s("result"))
    }
    @Test fun wrongOrMissingReceiptIsNotSuccess(){
        for(bad in listOf(receipt.put("proof","其他"),receipt.put("groupId","wrong"),receipt.put("operation","新增"),
                receipt.put("id","other"),receipt.apply{o("item").put("price",14)},J())){
            assertEquals("change_unconfirmed",assertThrows(CloudError::class.java){
                resolveChange(entry,null){_,_->bad}
            }.code)
        }
        for(status in listOf(401,403,409,429)){
            var calls=0
            assertEquals(status,assertThrows(CloudError::class.java){
                resolveChange(entry,null){_,_->calls++;throw CloudError(status,"denied")}
            }.status)
            assertEquals(1,calls)
        }
    }
    @Test fun reviewMatchesDecisionAndNeverPromotesConflict(){
        val vote=obj("ok" to true,"reason" to "已核对")
        val conflict=receipt.put("result","版本冲突").put("explanation","已核对")
        assertEquals("版本冲突",resolveChange(entry,vote){_,_->conflict}.s("result"))
        assertThrows(CloudError::class.java){resolveChange(entry,vote){_,_->receipt}}
        assertThrows(CloudError::class.java){resolveChange(entry,vote){_,_->conflict.put("result","已驳回")}}
    }
    @Test fun conflictSeparatesTheFrozenPriceFromTheProposedPrice(){
        val current=obj("id" to entry.o("item").id(),"status" to "供应","priceCents" to 1400,"revision" to 5)
        val conflict=receipt.put("result","版本冲突").put("current",current)
        ui.setContent{MealTheme{ChangeStatus(conflict)}}
        ui.onNodeWithText("版本冲突").assertIsDisplayed()
        ui.onNodeWithText("冲突时 · ¥14").assertIsDisplayed()
        ui.onNodeWithText("已采纳").assertDoesNotExist()
        current.put("status","待核实")
        assertFalse(conflict.conflictSummary().contains("¥14"))
        current.put("status","供应").put("id","other")
        assertFalse(conflict.conflictSummary().contains("¥14"))
    }
    @Test fun noPrivateMealUndoWhenManagingPublicWork(){
        val b=Bites()
        b.me=obj("uid" to "test","role" to "student","user" to "student")
        b.f=MealScope("粤海","2026-12-21","午餐")
        b.gate=Gate.App
        b.undoId="private-meal"
        b.stack=listOf(Target(Route.Mine),Target(Route.Groups))
        ui.setContent{MealTheme{AppRoot(b)}}
        ui.onNodeWithText("维护小组").assertIsDisplayed()
        ui.onNodeWithText("撤销修改").assertDoesNotExist()
        ui.onNodeWithContentDescription("刷新").assertDoesNotExist()
        ui.onNodeWithText("刷新").assertHasClickAction()
        ui.runOnIdle{b.back()}
        ui.onNodeWithText("撤销修改").assertHasClickAction()
    }
    @Test fun studentsCanVolunteerButNeverGrantThemselvesReview(){
        val b=Bites()
        b.me=obj("uid" to "test","role" to "student","user" to "student")
        b.f=MealScope("粤海","2026-12-21","午餐")
        b.stack=listOf(Target(Route.Mine))
        ui.setContent{MealTheme{Content(b)}}
        ui.onNodeWithText("维护小组").performScrollTo().assertHasClickAction()
        ui.onNodeWithText("审核").assertDoesNotExist()
    }
    @Test fun groupLinkRequiresLoginAndCanBeCancelled(){
        val target=routeOf("groups")
        assertNotNull(target)
        val b=Bites()
        b.gate=Gate.App
        b.go(target!!)
        assertEquals(Gate.Login,b.gate)
        b.cancel()
        assertEquals(Route.Home,b.route)
        assertNull(b.pending)
    }
}
