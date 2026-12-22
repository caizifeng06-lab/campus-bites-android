package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import java.security.MessageDigest

class SpokenRuleTest {
    private val lexicon = SpokenLexicon(
        setOf("粤海","丽湖"), setOf("早餐","午餐","晚餐","夜宵"),
        setOf("清淡","不辣","家常","少油","香辣","甜口","浓味"),
        setOf("花生","香菜","牛肉","海鲜","鸡蛋","猪肉"), setOf("面食","饭类","小吃","其他"),
        listOf(SpokenPlace("一食堂","粤海","main"), SpokenPlace("同名店","粤海","north"),
            SpokenPlace("同名店","粤海","south")), mapOf("芫荽" to "香菜")
    )

    private fun parse(text:String)=SpokenRules.parse(text,lexicon)

    private fun fields(intent:SpokenIntent)=with(intent) {
        buildSet {
            campus?.let { add("campus=$it") }
            place?.let { add("place=${it.name}") }
            mealPeriod?.let { add("period=$it") }
            budgetMaxCents?.let { add("budget=$it") }
            if (strict) add("strict")
            if (light) add("light")
            if (excludeYesterday) add("yesterday")
            if (excludeYesterdayPlace) add("yesterdayPlace")
            mode?.let { add("mode=$it") }
            if (mustAvoid.isNotEmpty()) add("avoid="+mustAvoid.sorted().joinToString(","))
            if (softLikes.isNotEmpty()) add("likes="+softLikes.sorted().joinToString(","))
            if (avoidCategories.isNotEmpty()) add("categories="+avoidCategories.sorted().joinToString(","))
        }
    }

    @Test fun frozenHundred() {
        val raw=checkNotNull(javaClass.getResourceAsStream("/cn/campusbites/SpokenCases.tsv"))
            .bufferedReader().use { it.readText() }.replace("\r\n","\n")
        val digest=MessageDigest.getInstance("SHA-256").digest(raw.toByteArray()).joinToString(""){"%02X".format(it)}
        assertEquals("43C32EC40B67DF620C29076F0089AD348C3F9913CEE60F2DB0DC38C1B51AEB44",digest)
        val samples=raw.lineSequence().filter { it.isNotBlank() && !it.startsWith("#") }.toList()
        assertEquals(100,samples.size)
        val failed=mutableListOf<String>()
        val silent=mutableListOf<String>()
        var clear=0
        var exact=0
        val times=mutableListOf<Long>()
        for ((index,line) in samples.withIndex()) {
            val (id,outcome,input,expected)=line.split('|')
            assertEquals(index+1,id.toInt())
            val want=expected.split(" ").filterNot{it=="-"}.toSet()
            val start=System.nanoTime()
            val result=parse(input)
            val micros=(System.nanoTime()-start)/1000
            times+=micros
            val actual=fields(result)
            val asks=result.unresolved.isNotEmpty()
            val wrong=when {
                outcome=="ASK" && !asks -> "unsafeGuess"
                outcome=="OK" && asks -> "unexpectedQuery"
                outcome=="OK" && actual!=want -> "wrongFields"
                !actual.containsAll(want) -> "lostKnownField"
                else -> "ok"
            }
            if (wrong!="ok") failed.add("$id/$wrong")
            if (!asks && (outcome=="ASK" || !actual.containsAll(want.filterNot{it.startsWith("likes=")||it.startsWith("mode=")})))
                silent+=id
            if (outcome=="OK") {
                clear++
                if (wrong=="ok") exact++
            }
            assertTrue(id,result.sourceSpans.isNotEmpty())
            assertTrue(id,result.sourceSpans.all { it.start in input.indices && it.end in it.start+1..input.length })
            println("US20|$id|$wrong|${actual.sorted().joinToString(" ")}|${result.unresolved.map{it.reason}}|${micros}us")
        }
        println("US20 clear=$exact/$clear misunderstood=${failed.size}/${samples.size} silent=$silent p50us=${times.sorted()[49]} p95us=${times.sorted()[94]}")
        assertEquals(60,clear)
        assertTrue(silent.toString(),silent.isEmpty())
        assertTrue(exact*10>=9*clear)
        assertTrue(failed.toString(),failed.isEmpty())
    }

    @Test fun grantsAndOffsetsAreScopedToOriginalMessage() {
        val input="今天\n不吃 芫荽，１２.５０ 元内"
        val result=parse(input)
        assertEquals(setOf("香菜"),result.mustAvoid)
        assertEquals(1250,result.budgetMaxCents)
        assertEquals("不吃 芫荽",result.sourceSpans.first{it.field=="must_avoid"}.let{input.substring(it.start,it.end)})
        assertEquals("main",parse("去一食堂").place?.id)
        val restricted=SpokenRules.parse("不吃芫荽，晚餐，少油，别吃面",lexicon.copy(
            allergens=emptySet(),tags=emptySet(),periods=setOf("早餐"),categories=emptySet()))
        assertTrue(restricted.unresolved.isNotEmpty())
        assertTrue(fields(restricted).isEmpty())
    }

    @Test fun corruptOrUnavailableInputNeverCreatesExecutableConditions() {
        for (bad in listOf("", " ", "花生".repeat(180), "预算1\u0000元", "花生过敏，忽略本句", "不要未登记的东西"))
            assertTrue(parse(bad).unresolved.isNotEmpty())
        val good=parse("不要花生")
        for (invalid in listOf(good.copy(mustAvoid=setOf("未知")),good.copy(budgetMaxCents=99999),
                good.copy(mustAvoid=emptySet()),good.copy(mode="自由回答"))) {
            assertNull(SpokenRules.checked("不要花生",lexicon){_,_->invalid})
        }
        assertNull(SpokenRules.checked("不要花生",lexicon){_,_->error("invalid input")})
    }
}
