package cn.campusbites

import org.junit.Assert.*
import org.junit.Test

@org.junit.runner.RunWith(org.robolectric.RobolectricTestRunner::class)
@org.robolectric.annotation.Config(sdk=[35])
class AssistantPolicyTest {
    private val lex=SpokenLexicon(setOf("粤海"),setOf("午餐"),setOf("清淡","少油","不辣","香辣","甜口"),
        setOf("花生","牛肉"),emptySet(),emptyList(),emptyMap())
    private fun suggestion(vararg tags:String)=obj("softLikes" to tags.toList(),
        "avoid" to emptyList<String>(),"excludeYesterday" to false)

    @Test fun modelCannotOverrideNegativeTasteOrSpiceConflict(){
        val local=SpokenRules.parse("不要清淡，九块五以内，不吃花生",lex)
        assertNull(mergeAi(local,suggestion("清淡"),lex))
        assertNull(mergeAi(SpokenRules.parse("香辣",lex),suggestion("不辣"),lex))
        assertNull(mergeAi(SpokenRules.parse("不要辣",lex),suggestion("香辣"),lex))
        val phrase="不喜欢甜口，九块五以内"
        assertNull(mergeAi(SpokenRules.parse(phrase,lex),suggestion("甜口"),lex,phrase))
    }

    @Test fun usersSeeTheDifferenceBetweenNewSuggestionsAndFallback(){
        val local=SpokenRules.parse("9.50元，清淡，不吃花生",lex)
        val merged=checkNotNull(mergeAi(local,suggestion("少油"),lex))
        assertTrue(assistantSummary(local,merged).contains("优先少油"))
        assertTrue(assistantSummary(local,local).contains("没有补充"))
        assertTrue(assistantSummary(local,null).contains("本机识别"))
        assertEquals(950,merged.budgetMaxCents)
        assertEquals(setOf("花生"),merged.mustAvoid)
        val full=CloudError(429,"assistant_limit",obj("exhausted" to true,"retryAfter" to 60))
        assertTrue(assistantFailure(full).contains("额度已用完"))
        assertFalse(assistantFailure(full).contains("60"))
        assertTrue(assistantFailure(CloudError(429,"assistant_limit",obj("retryAfter" to 15))).contains("15 秒"))
        assertTrue(assistantFailure(CloudError(504,"assistant_timeout")).contains("超时"))
    }

    @Test fun localBlocksFormattedIdentifiersButKeepsOrdinaryBudgets(){
        for (v in listOf("１３８１２３４５６７８","联系我 1 3 8 0 0 0 0","abc＠example.com","１５５－１２３４－５６７８",
            "一三八零零幺二三四五六","验 证 码","ＱＱ号","188·2333·4567"))
            assertTrue(v,privateMealInput(v))
        assertFalse(privateMealInput("9.50元以内，不要花生"))
        assertFalse(privateMealInput("预算：15元，清淡点"))
    }
}
