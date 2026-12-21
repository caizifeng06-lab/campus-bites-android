package cn.campusbites

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.exifinterface.media.ExifInterface
import java.io.ByteArrayOutputStream
import java.time.LocalDate
import java.time.ZoneOffset
import java.util.UUID
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class PhotoContributionTest {
    @Test fun withdrawnPhotoShowsCurrentReasonInsteadOfOldApproval(){
        val row=obj("explanation" to "同意发布","state" to "approved")
        assertEquals("同意发布",row.photoDecisionNote())
        row.put("state","withdrawn").put("withdrawal","作者收回授权")
        assertEquals("撤回理由 · 作者收回授权",row.photoDecisionNote())
        row.remove("withdrawal")
        assertFalse(row.photoDecisionNote().contains("同意发布"))
        row.put("state","rejected").put("explanation","无法核实")
        assertEquals("无法核实",row.photoDecisionNote())
    }

    private val request=UUID.randomUUID().toString()
    private val item=obj("id" to UUID.randomUUID().toString(),"revision" to 4,"campus" to "甲")
    private val day="2026-12-21"
    private val now=LocalDate.parse(day).atStartOfDay().toEpochSecond(ZoneOffset.ofHours(8))+43200
    private val pic=CleanPhoto(byteArrayOf(1,2,3),byteArrayOf(2,3))

    @Test fun noReceiptWithoutRightsKnownDateAndExplicitConsent(){
        fun draft(consent:Boolean, date:String=day, author:String="食客", reason:String="午餐") =
            photoRequest(request,item,7,now,reason,false,pic,author,date,consent)
        assertNull(draft(false))
        assertNull(draft(true,""))
        assertNull(draft(true,"2026-02-29"))
        assertNull(draft(true,"2026-12-22"))
        assertNull(draft(true,author=" "))
        assertNull(draft(true,reason=" "))
        assertNull(draft(true,author="<匿名>"))
        val ready=requireNotNull(draft(true))
        assertEquals(item.id(),ready.s("offer"))
        assertEquals(7,ready.i("base"))
        assertEquals(4,ready.i("revision"))
        assertEquals("submit",ready.s("operation"))
        assertEquals(request,ready.id())
        val photo=ready.o("photo")
        assertTrue(photo.getBoolean("consent"))
        assertEquals("AQID",photo.s("jpeg"))
        assertEquals(listOf("AgM="),photo.strings("variants"))
        assertEquals(now-43200,photo.getLong("capturedAt"))
        assertEquals(now+365L*86400,photo.getLong("validUntil"))
    }

    @Test fun reportRejectedAtExpiryBeforeAnyWrite() {
        val media=obj("url" to "/v2/media/"+item.id()+"/1/test","validUntil" to now)
        item.put("media",media)
        fun submit()=photoRequest(request,item,7,now,"照片不符",true,null,"","",false)
        assertNull(submit())
        media.put("validUntil",now+1L)
        assertNotNull(submit())
        media.put("validUntil",(now+1L).toString())
        assertNull(submit())
        media.put("validUntil",now+1L).put("status","withdrawn")
        assertNull(submit())
    }

    @Test fun reportNeverSendsEarlierDraftOrUnboundTarget(){
        fun report()=photoRequest(request,item,7,now,"照片不符",true,pic,"作者",day,true)
        assertNull(report())
        item.put("media",obj("url" to "/v2/media/"+item.id()+"/1/test"))
        val body=requireNotNull(report())
        assertEquals("report",body.s("operation"))
        assertFalse(body.has("photo"))
        assertFalse(body.toString().contains("作者"))
        item.put("revision",-1)
        assertNull(report())
    }

    @Test fun scopeAndOwnershipOverrideUntrustedReviewFlags(){
        val student=obj("role" to "student","scopes" to listOf("甲"))
        val editor=obj("role" to "maintainer","scopes" to listOf("甲"))
        val row=obj("state" to "pending","mine" to false,"canReview" to true,"campus" to "甲")
        assertFalse(mayReviewPhoto(student,"甲",row))
        assertFalse(mayReviewPhoto(editor,"乙",row))
        assertTrue(mayReviewPhoto(editor,"甲",row))
        assertFalse(mayReviewPhoto(editor,"甲",row.put("canReview",false)))
        assertFalse(mayReviewPhoto(editor,"甲",row.put("canReview",true).put("mine",true)))
        assertTrue(mayWithdrawPhoto(row))
        assertFalse(mayWithdrawPhoto(row.put("state","approved").put("operation","report")))
        assertTrue(mayWithdrawPhoto(row.put("operation","submit")))
        assertFalse(mayWithdrawPhoto(row.put("state","withdrawn")))
    }

    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Test
    fun nonJpegIsReencodedAndStrippedInMemory(){
        val source=Bitmap.createBitmap(2160,1080,Bitmap.Config.ARGB_8888)
        val bytes=ByteArrayOutputStream().also{source.compress(Bitmap.CompressFormat.PNG,100,it)}.toByteArray()
        val picture=cleanPhoto(bytes)
        val decoded=BitmapFactory.decodeByteArray(picture.jpeg,0,picture.jpeg.size)
        assertEquals(1440,decoded.width)
        assertEquals(720,decoded.height)
        val thumb=requireNotNull(picture.thumb)
        assertTrue(thumb.size + picture.jpeg.size<=1024*1024)
        assertEquals(0xff,picture.jpeg.first().toInt() and 255)
        assertNull(ExifInterface(picture.jpeg.inputStream()).getAttribute(ExifInterface.TAG_GPS_LATITUDE))
        assertTrue(runCatching{cleanPhoto(byteArrayOf(0,1,2))}.isFailure)
        val photo=requireNotNull(photoRequest(request,item,7,now,"午餐",false,picture,"作者",day,true)).o("photo")
        val digest=java.security.MessageDigest.getInstance("SHA-256").digest(picture.jpeg).joinToString(""){"%02x".format(it)}
        photo.put("width",1440).put("height",720).put("sha256",digest)
        assertEquals(listOf(1440,360),reviewPhotos(photo).map{it.width})
        photo.put("variants",A().put(photo.s("jpeg")))
        assertTrue(runCatching{reviewPhotos(photo)}.isFailure)
        photo.put("variants",A().put("YQ=="))
        assertTrue(runCatching{reviewPhotos(photo)}.isFailure)
        photo.put("variants",A()).put("sha256","0".repeat(64))
        assertTrue(runCatching{reviewPhotos(photo)}.isFailure)
    }
}
