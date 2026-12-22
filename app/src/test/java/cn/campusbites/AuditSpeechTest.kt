package cn.campusbites

import java.io.File
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** US20 · B01. Independent 0.6.0 audit inputs in source order.
 * The original CSV records observations only. These expectations come from
 * the sentences and the decision rules, never the previous parser output.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class AuditSpeechTest {
    private enum class Kind { CLEAR, AMBIGUOUS, UNSUPPORTED }
    private data class Case(val input:String, val intent:SpokenIntent, val kind:Kind=Kind.CLEAR)

    private fun defaults():SpokenLexicon {
        // Same bootstrap file as server/policy.py install(). No place names in this set.
        val source=listOf(File("../tools/defaults.json"),File("tools/defaults.json")).first { it.isFile }
        val seed=JSONObject(source.readText().removePrefix("\uFEFF"))
        val cfg=seed.getJSONObject("configuration")
        fun JSONObject.words(key:String):Set<String> = getJSONArray(key).let { values ->
            (0 until values.length()).map { values.getString(it) }.toSet()
        }
        val aliases=cfg.getJSONObject("synonyms")
        return SpokenLexicon(seed.words("campuses"),cfg.words("periods"),cfg.words("tags"),
            cfg.words("allergens"),cfg.words("categories"),emptyList(),
            aliases.keys().asSequence().associateWith { aliases.getString(it) })
    }

    private val cases=listOf(
        Case("九块五以内，清淡", SpokenIntent(budgetMaxCents=950,light=true)),
        Case("预算不超过十五块钱", SpokenIntent(budgetMaxCents=1500)),
        Case("十块钱以下，不吃牛肉和猪肉", SpokenIntent(budgetMaxCents=1000,mustAvoid=setOf("牛肉","猪肉"))),
        Case("别超过12元，别放香菜", SpokenIntent(budgetMaxCents=1200,mustAvoid=setOf("香菜"))),
        Case("不要花生，也不要香菜", SpokenIntent(mustAvoid=setOf("花生","香菜"))),
        Case("花生过敏，不要海鲜", SpokenIntent(mustAvoid=setOf("花生","海鲜"))),
        Case("我对花生过敏", SpokenIntent(mustAvoid=setOf("花生"))),
        Case("花生和海鲜都不能吃", SpokenIntent(mustAvoid=setOf("花生","海鲜"))),
        Case("不能吃辣也不要香菜", SpokenIntent(strict=true,mustAvoid=setOf("香菜"))),
        Case("不吃辣，预算15元", SpokenIntent(strict=true,budgetMaxCents=1500)),
        Case("今天不想再吃昨天那道菜", SpokenIntent(excludeYesterday=true)),
        Case("昨天吃过的不要了", SpokenIntent(excludeYesterday=true)),
        Case("想吃点清淡的，十五块以内", SpokenIntent(light=true,budgetMaxCents=1500)),
        Case("来点少油的，预算不超过十二块", SpokenIntent(softLikes=setOf("少油"),budgetMaxCents=1200)),
        Case("清淡点，不要面条", SpokenIntent(light=true,avoidCategories=setOf("面食"))),
        Case("不要香菜，花生也不要", SpokenIntent(mustAvoid=setOf("香菜","花生"))),
        Case("不要辣，也不要花生", SpokenIntent(strict=true,mustAvoid=setOf("花生"))),
        Case("不吃牛肉，猪肉也不吃", SpokenIntent(mustAvoid=setOf("牛肉","猪肉"))),
        // Neither the whole group total nor an even split is a confirmed personal cap.
        Case("两个人，一共三十块", SpokenIntent(),Kind.UNSUPPORTED),
        // 吃饭 can mean a meal or rice. Keep the noodle restriction in either case.
        Case("我想吃饭，不吃面", SpokenIntent(avoidCategories=setOf("面食")),Kind.AMBIGUOUS),
        Case("今天午饭不超过15块，别推荐昨天吃的",
            SpokenIntent(mealPeriod="午餐",budgetMaxCents=1500,excludeYesterday=true)),
        Case("能不能来点不辣的", SpokenIntent(strict=true)),
        Case("预算10元，不能加花生", SpokenIntent(budgetMaxCents=1000,mustAvoid=setOf("花生"))),
        Case("十元以内，不要放花生和香菜", SpokenIntent(budgetMaxCents=1000,mustAvoid=setOf("花生","香菜")))
    )

    @Test fun auditTwentyFour() {
        val lexicon=defaults()
        assertEquals(24,cases.distinctBy { it.input }.size)
        val errors=mutableListOf<String>()
        var clearExact=0
        var silentLoss=0
        for ((i,case) in cases.withIndex()) {
            val actual=SpokenRules.parse(case.input,lexicon)
            val fields=actual.copy(unresolved=emptyList(),sourceSpans=emptyList())
            val asks=actual.unresolved.isNotEmpty()
            val mustAsk=case.kind!=Kind.CLEAR
            val validSpans=actual.sourceSpans.isNotEmpty() && actual.sourceSpans.all {
                it.start in case.input.indices && it.end in it.start+1..case.input.length
            } && actual.unresolved.all { it.span in actual.sourceSpans && it.reason.isNotBlank() }
            val expected=case.intent
            if (!asks && (mustAsk || !fields.mustAvoid.containsAll(expected.mustAvoid) ||
                !fields.avoidCategories.containsAll(expected.avoidCategories) ||
                expected.strict && !fields.strict || expected.excludeYesterday && !fields.excludeYesterday ||
                expected.budgetMaxCents!=fields.budgetMaxCents || expected.mealPeriod!=fields.mealPeriod)) silentLoss++
            if (fields!=expected || asks!=mustAsk || !validSpans)
                errors+="B01-"+(i+1)+" "+case.input+" expected="+expected+" ask="+mustAsk+" actual="+actual
            else if (!mustAsk) clearExact++
            println("B01|"+(i+1)+"|"+case.kind+"|ask="+asks+"|match="+(fields==expected))
        }
        println("B01 clear="+clearExact+"/22 silentLoss="+silentLoss+" other=2")
        assertTrue(errors.joinToString("\n"),errors.isEmpty())
        assertEquals(0,silentLoss)
        assertEquals(22,clearExact)
    }
}
