package cn.campusbites

import android.graphics.Bitmap
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class OrderScanTest {
    private val row=OrderLine("a".repeat(64),"鸡蛋面","南门面馆","","","9.50")
    @Test fun noUploadWithoutConsent(){
        val bitmap=Bitmap.createBitmap(800,1600,Bitmap.Config.ARGB_8888)
        assertNull(orderScanBody(bitmap,false))
        val req=requireNotNull(orderScanBody(bitmap,true))
        assertEquals(setOf("consent","kind","version","platform","jpeg"),req.keys().asSequence().toSet())
        assertEquals("meituan",req.s("platform"))
        assertEquals(1232,orderCrop(bitmap,.14f,.91f).height)
    }
    @Test fun centsAndUnknownsRemainDistinct(){
        for(c in 949..951){
            val fields=row.copy(amount="9."+c%100).fields("2026-12-21")!!
            assertEquals(c,fields.i("priceCents"))
            assertEquals("",fields.s("period"))
            assertEquals("",fields.s("day"))
        }
        assertTrue(row.copy(amount="").fields("2026-12-21")!!.isNull("priceCents"))
        assertNull(row.copy(day="2026-12-22").fields("2026-12-21"))
        assertNull(row.copy(amount="9.509").fields("2026-12-21"))
    }
    @Test fun duplicatesSkippedAndSourceOnlyConfirmed(){
        val duplicate=row.copy(key="d".repeat(64),duplicate=true)
        assertNull(orderBatch(listOf(duplicate),"2026-12-21"))
        val batch=orderBatch(listOf(row,duplicate),"2026-12-21")!!
        assertEquals(1,batch.rows().size)
        assertFalse(batch.toString().contains("jpeg"))
        assertFalse(batch.toString().contains("rating"))
        assertTrue(batch.getBoolean("confirmed"))
        assertNull(orderBatch(listOf(row.copy(similar=true)),"2026-12-21"))
        assertNotNull(orderBatch(listOf(row.copy(similar=true,allowSimilar=true)),"2026-12-21"))
    }
    @Test fun malformedProviderAndInexactPriceAreRejected(){
        val fields=row.fields("2026-12-21")!!.put("duplicate",false).put("similar",false)
        val reply=obj("version" to 1,"kind" to "order_import","platform" to "meituan","items" to listOf(fields))
        assertEquals("9.5",orderLines(reply,listOf("午餐")).single().amount)
        fields.put("priceCents",950.1)
        assertThrows(IllegalArgumentException::class.java){orderLines(reply,listOf("午餐"))}
        fields.put("priceCents",950)
        reply.put("platform","jd")
        assertThrows(IllegalArgumentException::class.java){orderLines(reply,listOf("午餐"))}
    }
}
