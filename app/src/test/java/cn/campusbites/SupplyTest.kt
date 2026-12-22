package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class SupplyTest {
    private val id="00000000-0000-4000-8000-000000000001"
    private fun variant(w:Int,c:String):J{
        val sha=c.repeat(64)
        return obj("width" to w,"height" to w/2,"url" to "/v2/media/$id/2/$sha","sha256" to sha)
    }
    private fun image()=variant(1440,"a").apply{
        put("offerId",id);put("revision",2);put("author","合成维护者");put("status","approved")
        put("kind","本店实拍");put("source","用户自摄");put("license","作者授权")
        put("terms","仅授权食间展示");put("validUntil",2000);put("capturedAt",100)
        put("variants",A(listOf(variant(320,"b"),variant(720,"c"),variant(1440,"a"))))
    }
    @Test fun fractionalOrStringRevisionCannotSelectAnApprovedPhoto() {
        for (revision in listOf(2.25, 2.0, "2", "2.1", true)) {
            assertNull("revision=$revision", CloudApi.photoRef(image().put("revision",revision),200,1400))
        }
        assertNotNull(CloudApi.photoRef(image().put("revision",2L),200,1400))
    }
    @Test fun invalidGrantTimesNeverExtendPermission() {
        for (key in listOf("validUntil","capturedAt")) {
            for (value in listOf<Any>("1500",1500.75, J.NULL, true)) {
                val now = if (key == "validUntil") 1400L else 1501L
                assertNull(key,CloudApi.photoRef(image().put(key,value),200,now))
            }
        }
        assertNotNull(CloudApi.photoRef(image(),200,1999))
        assertNull(CloudApi.photoRef(image(),200,2000))
    }
    @Test fun badSizeRejectsTheOriginalAndSkipsOnlyDamagedVariants() {
        for (key in listOf("width","height")) {
            assertNull(CloudApi.photoRef(image().put(key,255.5),200,1400))
            val mistyped=image().apply{getJSONArray("variants").getJSONObject(0).put(key,"320")}
            assertEquals(720,CloudApi.photoRef(mistyped,200,1400)?.width)
        }
    }
    @Test fun supplyConflictsAndExpiryMustDisableSelection(){
        val f=MealScope("甲","2026-12-21","午餐")
        val item=obj("id" to id,"name" to "测试","place" to "档口","campus" to f.campus,
            "source" to "隔离","kind" to "校内","status" to "供应","revision" to 1,
            "priceCents" to 1200,"checked" to f.day,"period" to f.period,"verifiedAt" to 10,"expiresAt" to 20)
        for(state in listOf("conflict","expired","pending","closed")){
            item.put("supplyState",state)
            assertThrows(CloudError::class.java){checkOffer(item,f,true)}
        }
        checkOffer(item.put("supplyState","verified"),f,true)
    }
    @Test fun onlyTheDeclaredPhotoCanBeDisplayed(){
        assertNotNull(CloudApi.photoRef(image()))
        assertEquals(1440,CloudApi.photoRef(image(),1300,1400)?.width)
        assertEquals(320,CloudApi.photoRef(image(),220,1400)?.width)
        assertEquals(720,CloudApi.photoRef(image(),520,1400)?.width)
        assertEquals(1440,CloudApi.photoRef(image(),2500,1400)?.width)
        assertNull(CloudApi.photoRef(image(),200,2000))
        val bad=image().apply{getJSONArray("variants").getJSONObject(0).put("url","https://example.org/other")}
        assertEquals(720,CloudApi.photoRef(bad,200,1400)?.width)
        assertNull(CloudApi.photoRef(image().put("offerId","other")))
        assertNull(CloudApi.photoRef(image().put("license","未授权")))
        assertNull(CloudApi.photoRef(image().put("status","withdrawn")))
    }
}
