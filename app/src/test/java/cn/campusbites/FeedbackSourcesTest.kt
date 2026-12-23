package cn.campusbites

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35], qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class FeedbackSourcesTest {
    @get:Rule val ui = createComposeRule()

    private fun receipt(id:String, action:String, at:Long, offer:String="x") =
        obj("id" to id,"at" to at,"name" to "牛肉面","offer" to offer,"location" to "一食堂 · "+id,
            "note" to "太油","action" to action,"period" to "午餐","day" to "2026-12-20")

    private val first = receipt("03号窗口","以后少油",1)
    private val second = receipt("09号窗口","以后少油",2,"y")
    private val latest = receipt("最新","仅记录",3)
    private val b=Bites().apply {
        cfg=obj("config_version" to 9)
        f=MealScope("粤海","2026-12-21","午餐")
        me=obj("uid" to "one","revision" to 5,"meals" to listOf(first,latest,second))
        rank=obj("effective" to obj("lessOilSources" to listOf(first.id(),second.id())))
    }

    @Test fun deferredRankMustReloadOnMineButAnEmptyCandidateListIsValid(){
        b.rank=J()
        assertTrue(b.needsFeedbackSnapshot(Route.Mine))
        assertFalse(b.needsFeedbackSnapshot(Route.Records))
        assertTrue(b.feedbackSources().active.isEmpty())
        b.rank=obj("items" to emptyList<J>(),"effective" to obj())
        assertFalse(b.needsFeedbackSnapshot(Route.Mine))
        b.me=J()
        b.rank=J()
        assertFalse(b.needsFeedbackSnapshot(Route.Mine))
    }

    @Test fun receiptBreaksTimestampTiesWithoutOverridingNewerFeedback(){
        val tied=receipt("刚记的","以后少油",3)
        val receipt=MealCompletion("request",tied.id(),5)
        assertSame(tied,latestFeeling(listOf(latest,tied),receipt))
        assertSame(latest,latestFeeling(listOf(latest,first),receipt))
        tied.put("at",2)
        assertSame(latest,latestFeeling(listOf(latest,tied),receipt))
    }

    @Test fun olderRulesStayVisibleAndWithdrawalTargetsOneReceiptOnly(){
        val sources=b.feedbackSources()
        assertEquals(listOf(second,first),sources.active)
        assertSame(latest,sources.latest)
        assertEquals(0,sources.pendingCount)
        val data=sources.withdrawal(first)
        assertEquals(first.id(),data.s("mealId"))
        assertEquals("仅记录",data.s("action"))
        assertEquals(2,data.length())
        assertTrue(sources.consequence(first).contains("还有 1 餐"))
        first.put("action","仅记录")
        b.rank.o("effective").put("lessOilSources",A(listOf(second.id())))
        assertEquals(listOf(second),b.feedbackSources().active)
        assertEquals("太油",first.s("note"))
        b.me=J()
        assertTrue(b.feedbackSources().active.isEmpty())
        assertNull(b.feedbackSources().latest)
    }

    @Test fun avoidRequiresExactOfferAndWithdrawalPreservesIndependentBlock(){
        first.put("action","只避开这道菜")
        b.me.put("blocked",A(listOf("x")))
        val link=obj("mealId" to first.id(),"offer" to "y")
        b.rank=obj("effective" to obj("avoidedMealSources" to listOf(link)))
        assertTrue(b.feedbackSources().active.isEmpty())
        link.put("offer","x")
        assertEquals(listOf(first),b.feedbackSources().active)
        assertTrue(b.feedbackSources().consequence(first).contains("独立避雷"))
        link.put("offer","")
        first.put("offer","")
        assertTrue(b.feedbackSources().active.isEmpty())
    }

    @Test fun pendingNeedsDistinctVerifiedRowsAndCurrentCampusAndConfig(){
        first.put("action","仅记录")
        second.put("action","仅记录")
        val proof=obj("mealId" to latest.id(),"action" to "以后少油","threshold" to 2,
            "sources" to listOf(first.id(),latest.id()),"campus" to "粤海","config_version" to 9)
        b.rank=obj("effective" to obj(),"feedbackSuggestion" to proof)
        assertTrue(b.feedbackSources().active.isEmpty())
        assertEquals(2,b.feedbackSources().pendingCount)
        proof.put("campus","丽湖")
        assertEquals(0,b.feedbackSources().pendingCount)
        proof.put("campus","粤海").put("config_version",8)
        assertEquals(0,b.feedbackSources().pendingCount)
        proof.put("config_version",9).put("sources",A(listOf(latest.id(),latest.id())))
        assertEquals(0,b.feedbackSources().pendingCount)
        proof.put("sources",A(listOf(latest.id(),"missing")))
        assertEquals(0,b.feedbackSources().pendingCount)
    }

    @Test fun noRankingClaimForSingleEligibleOffer(){
        b.rank.put("total",1).put("items",A(listOf(obj("rank" to 1,"name" to "牛肉面",
            "factors" to listOf(obj("key" to "lessOil","promoted" to true,
                "source" to "feedback","withoutRank" to 2))))))
        assertFalse(lastEffect(first,b.rank).contains("第 "))
    }

    @Test fun reasonLinksOnlyToMatchingOilSources(){
        first.put("action","只避开这道菜")
        b.rank.o("effective").put("lessOilSources",A(listOf(second.id())))
            .put("avoidedMealSources",A(listOf(obj("mealId" to first.id(),"offer" to "x"))))
        val item=obj("name" to "清汤抄手","priceCents" to 950,"shortReason" to "符合本餐条件",
            "factors" to listOf(obj("key" to "lessOil","source" to "feedback")))
        ui.setContent { MealTheme { ReasonDialog(b,item,{},{}) } }
        ui.onNodeWithText("查看生效记录").performScrollTo().performClick()
        ui.onNodeWithText("09号窗口",substring=true).performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("03号窗口",substring=true).assertDoesNotExist()
        ui.onAllNodesWithText("仅撤回推荐调整").assertCountEquals(1)
        ui.runOnIdle { b.busy=true }
        ui.onNodeWithText("仅撤回推荐调整").assertIsNotEnabled()
    }

    @Test fun cancelAndAccountChangeDoNotCarryAWithdrawalForward(){
        ui.setContent { MealTheme { Column(Modifier.verticalScroll(rememberScrollState())) {
            FeedbackCard(b)
        } } }
        ui.onNodeWithText("当前生效").assertIsDisplayed()
        ui.onNodeWithText("最近感受").assertIsDisplayed()
        ui.onNodeWithText("查看生效记录").performClick()
        ui.onAllNodesWithText("仅撤回推荐调整").assertCountEquals(2)[0].performClick()
        ui.onNodeWithText("还有 1 餐",substring=true).assertIsDisplayed()
        ui.onNodeWithText("取消").performClick()
        ui.onNodeWithText("确认撤回").assertDoesNotExist()
        ui.onAllNodesWithText("仅撤回推荐调整")[0].performClick()
        ui.runOnIdle { b.me=obj("uid" to "two","revision" to 5) }
        ui.onNodeWithText("确认撤回").assertDoesNotExist()
        ui.onNodeWithText("牛肉面",substring=true).assertDoesNotExist()
    }
}
