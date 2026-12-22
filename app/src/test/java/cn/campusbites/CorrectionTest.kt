package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class CorrectionTest {
    private val f=MealScope("甲","2026-12-21","午餐")
    private fun item()=obj("id" to "00000000-0000-4000-8000-000000000001","name" to "测试",
        "place" to "食堂","campus" to f.campus,"source" to "隔离","kind" to "校内",
        "status" to "供应","revision" to 1,"priceCents" to 1200,"checked" to f.day,
        "period" to f.period,"verifiedAt" to 10,"expiresAt" to 20,"supplyState" to "verified")

    @Test fun soldOutOrPausedCannotMasqueradeAsVerified(){
        for(status in listOf("售罄","窗口暂停","暂停供应","窗口关闭","待核实")){
            assertThrows(CloudError::class.java){checkOffer(item().put("status",status),f,true)}
        }
    }
    @Test fun invalidMoneyAndRevisionAreNotSilentlyCoerced(){
        for((key,value) in listOf("revision" to 1.25, "priceCents" to 100000, "price" to 11.999,
            "price" to 11, "price" to "12", "priceCents" to -1, "priceCents" to 12.5)){
            assertThrows(CloudError::class.java){checkOffer(item().put(key,value),f,true)}
        }
        checkOffer(item().put("price",12),f,true)
        checkOffer(item().put("price",0).put("priceCents",0),f,true)
    }
    @Test fun auditReadsSeparateEvidenceWithoutPublishingItOnTheDish(){
        val record=obj("operation" to "价格变更", "ingredients" to obj("mode" to "verify","proof" to "原包装"),
            "item" to obj("name" to "合成菜"))
        assertEquals("重新核实 · 原包装",record.ingredientDecision())
        record.o("ingredients").put("mode","clear")
        assertTrue(record.ingredientDecision().contains("清空"))
        record.o("ingredients").put("mode","omit")
        assertTrue(record.ingredientDecision().contains("期限不变"))
    }
    @Test fun staleCheckboxesAreNeverReusedAfterCancelOrClear(){
        val tags=setOf("清淡")
        val free=setOf("花生")
        for(mode in IngredientMode.entries){
            val row=J()
            mode.applyTo(row,tags,free," 标签原件 ")
            assertEquals(mode.wire,row.s("ingredientMode"))
            assertEquals(mode!=IngredientMode.OMIT,row.has("tags"))
            assertEquals(mode!=IngredientMode.OMIT,row.has("knownFree"))
            assertEquals(mode==IngredientMode.VERIFY,row.has("ingredientProof"))
            assertEquals(if(mode==IngredientMode.VERIFY)free else emptySet(),row.strings("knownFree").toSet())
        }
        assertFalse(IngredientMode.VERIFY.ready(tags,free," "))
        assertFalse(IngredientMode.VERIFY.ready(emptySet(),emptySet(),"来源"))
        assertFalse(IngredientMode.VERIFY.ready(tags,free,"证".repeat(161)))
    }
    @Test fun ingredientExpirationTriggersEarlierRefresh(){
        assertEquals(3L,refreshAfter(obj("server_time" to 11),listOf(item().put("ingredientExpiresAt",14))))
    }
}
