package cn.campusbites

import org.junit.Assert.*
import org.junit.Test

@org.junit.runner.RunWith(org.robolectric.RobolectricTestRunner::class)
@org.robolectric.annotation.Config(sdk=[35])
class AuditBoundaryTest {
    private val lex=SpokenLexicon(setOf("粤海"),setOf("午餐"),setOf("清淡","少油","不辣"),
        setOf("花生","香菜","牛肉","猪肉","海鲜"),setOf("面食","饭类"),emptyList(),emptyMap())

    @Test fun verifyExactBudgetInEveryRequest() {
        for ((text,n) in listOf("9.49元" to 949,"九块五以内，清淡" to 950,"9.51元" to 951)){
            val parsed=SpokenRules.parse(text,lex)
            assertEquals(n,parsed.budgetMaxCents)
            val s=spokenScope(MealScope("粤海","2026-12-21","午餐",budget=15),parsed)
            val j=s.request()
            assertEquals(n,j.i("budgetCents"))
            assertFalse(j.has("budget"))
            assertEquals(2,j.i("moneyVersion"))
            val plan=planPayload(obj("slots" to listOf(obj("period" to "午餐","budget" to "9.50")),
                "dayBudget" to "28.79"))
            assertEquals(950,plan.rows("slots").first().i("budgetCents"))
            assertEquals(2879,plan.i("dayBudgetCents"))
        }
        assertTrue(validAmount("0.01"))
        for(v in listOf("0","9.509","500.01","1e2","-1","1..2"))assertFalse(v,validAmount(v))
    }

    @Test fun independentPhrases(){
        for(x in listOf("预算不超过十五块钱","想吃点清淡的，十五块以内")){
            val p=SpokenRules.parse(x,lex)
            assertEquals(1500,p.budgetMaxCents)
            assertTrue(p.unresolved.isEmpty())
        }
        assertEquals(setOf("花生","海鲜"),SpokenRules.parse("花生和海鲜都不能吃",lex).mustAvoid)
        assertEquals(setOf("牛肉","猪肉"),SpokenRules.parse("不吃牛肉，猪肉也不吃",lex).mustAvoid)
        assertEquals(setOf("花生"),SpokenRules.parse("预算10元，不能加花生",lex).mustAvoid)
        assertTrue(SpokenRules.parse("两个人，一共三十块",lex).unresolved.isNotEmpty())
        assertTrue(SpokenRules.parse("9.509元",lex).unresolved.isNotEmpty())
    }
    @Test fun receiveWhatWeSend(){
        val a="0123456789ABCDEF"
        val msg="食间 · 清单\ncampusbites://open/lists/$a\n分享码 $a"
        assertEquals(a,collectionCode("lists",msg))
        for(k in listOf("lists","plans"))assertEquals(a,collectionCode(k,shareText(k,a)))
        assertEquals("AKMY2Z92",roomCode(shareText("rooms","AKMY2Z92")))
        assertNull(roomCode(shareText("rooms","AKMY2Z92")+"\n房间码 AKMY2Z93"))
        assertNull(collectionCode("plans",msg))
        assertNull(collectionCode("lists",msg.replaceAfterLast(" ","FEDCBA9876543210")))
        assertNull(collectionCode("lists",msg+"\ncampusbites://open/plans/$a"))
        assertNull(collectionCode("lists","任意文字 $a"))
    }

    @Test fun remoteNeverOverridesBudgetHardLimitsOrPendingQuestions(){
        val local=SpokenRules.parse("9.50元以内，花生过敏，避开昨天吃过的，随便一点",lex)
        assertTrue(local.unresolved.isNotEmpty())
        val reply=obj("softLikes" to listOf("少油"),"avoid" to listOf("香菜"),"excludeYesterday" to false)
        val merged=checkNotNull(mergeAi(local,reply,lex))
        assertEquals(950,merged.budgetMaxCents)
        assertTrue(merged.excludeYesterday)
        assertEquals(setOf("花生","香菜"),merged.mustAvoid)
        assertEquals(setOf("少油"),merged.softLikes)
        assertEquals(local.unresolved,merged.unresolved)
        assertNull(mergeAi(local,reply.put("priceCents",99),lex))
        assertTrue(privateMealInput("我的学号是12345678"))
        assertTrue(privateMealInput("student@example.org"))
        assertFalse(privateMealInput("九块五，不要香菜"))
    }

    @Test fun neverCarryGuestDraftAcrossSignout(){
        val b=Bites()
        b.gate=Gate.App
        val draft=SpokenReturn("昨天吃过的不要",SpokenIntent(excludeYesterday=true),
            MealScope("粤海","2026-12-21","午餐",yesterday=true),emptySet())
        b.signInForMeal(draft)
        assertEquals(Gate.Login,b.gate)
        b.cancel()
        assertEquals(Gate.App,b.gate)
        assertSame(draft,b.spokenReturn)
        b.logout()
        assertNull(b.spokenReturn)
    }
}
