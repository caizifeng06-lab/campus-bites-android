package cn.campusbites

import org.junit.Assert.*
import org.junit.Test

@org.junit.runner.RunWith(org.robolectric.RobolectricTestRunner::class)
@org.robolectric.annotation.Config(sdk=[35])
class FeedbackEffectTest {
    @Test fun onlyTheCurrentConfirmedSourceWithAChangedRankCanExplainTheLead(){
        val row=obj("id" to "a","action" to "以后少油")
        val factor=obj("key" to "lessOil","promoted" to true,"source" to "feedback","withoutRank" to 3)
        val item=obj("rank" to 1,"factors" to listOf(factor))
        val rank=obj("items" to listOf(item),"effective" to obj("lessOilSources" to listOf("a")))
        assertTrue(lastEffect(row,rank).contains("第 3 位"))
        factor.put("withoutRank",1)
        assertFalse(lastEffect(row,rank).contains("第 "))
        factor.put("withoutRank",2).put("promoted",false)
        assertFalse(lastEffect(row,rank).contains("第 "))
        factor.put("promoted",true)
        row.put("id","b")
        assertFalse(lastEffect(row,rank).contains("第 "))
        row.put("id","a").put("action","仅记录")
        assertFalse(lastEffect(row,rank).contains("第 "))
    }
}
