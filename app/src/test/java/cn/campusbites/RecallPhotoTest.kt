package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class RecallPhotoTest {
    private val offer = "00000000-0000-4000-8000-000000000001"
    private val sibling = "00000000-0000-4000-8000-000000000002"
    private val meal = "00000000-0000-4000-8000-000000000003"
    private val checksum = "a".repeat(64)

    private fun image(id: String = offer) = obj(
        "offerId" to id, "url" to "/v2/media/$id/2/$checksum", "sha256" to checksum,
        "width" to 640, "height" to 480, "revision" to 2, "status" to "approved",
        "author" to "隔离演练", "source" to "https://example.org/photo",
        "kind" to "同款参考", "terms" to "https://example.org/license", "license" to "CC0"
    )

    private fun receipt(source: String = "推荐") = obj(
        "id" to meal, "offer" to offer, "name" to "牛肉炒河粉", "source" to source,
        "priceCents" to 900, "spec" to "单份", "media" to image()
    )

    @Test fun receiptUsesOfferIdentityAndLeavesConfirmedSnapshotIntact() {
        for (source in listOf("推荐", "公开目录")) {
            val row = receipt(source)
            val snapshot = row.toString()
            assertEquals(offer, row.receiptOfferId())
            assertSame(row.o("media"), row.recallPhoto(row.receiptOfferId(), 1000))
            assertNull(row.recallPhoto(meal, 1000))
            assertEquals(snapshot, row.toString())
        }
    }

    @Test fun unlinkedAndHandEnteredMealsNeverBorrowPhotosOrShowMissingPhotoIcons() {
        for (source in listOf("手填", "手动录入", "粘贴", "")) {
            val row = receipt(source)
            assertEquals("", row.receiptOfferId())
            assertNull(row.recallPhoto(offer, 1000))
        }
        assertEquals("", receipt().put("offer", J.NULL).receiptOfferId())
    }

    @Test fun collectionUsesOnlyTheRequestedOfferEvenForSameNamedDishes() {
        val live = obj("id" to offer, "name" to "牛肉炒河粉", "priceCents" to 1050, "media" to image())
        assertSame(live.o("media"), live.recallPhoto(offer, 1000))
        assertNull(live.recallPhoto(sibling, 1000))
        live.put("media", image(sibling))
        assertNull(live.recallPhoto(offer, 1000))
        live.o("media").put("offerId", offer)
        assertNull(live.recallPhoto(offer, 1000))
    }

    @Test fun withdrawnOrIncompleteMediaCannotReusePreviousAuthorization() {
        val row = receipt()
        assertNotNull(row.recallPhoto(offer, 1000))
        for ((key, value) in listOf("status" to "revoked", "status" to J.NULL,
                "license" to "", "offerId" to J.NULL, "revision" to 3)) {
            row.put("media", image().put(key, value))
            assertNull(row.recallPhoto(offer, 1000))
        }
        row.put("media", J.NULL)
        assertNull(row.recallPhoto(offer, 1000))
    }

    @Test fun contributorPhotoRequiresCurrentServerTimeAndUnexpiredConsent() {
        val row = receipt()
        row.o("media").apply {
            put("kind", "本店实拍")
            put("source", "用户自摄")
            put("terms", "仅授权食间展示")
            put("license", "作者授权")
            put("capturedAt", 100)
            put("validUntil", 2000)
        }
        assertNull(row.recallPhoto(offer, 0))
        assertNull(row.recallPhoto(offer, 99))
        assertNotNull(row.recallPhoto(offer, 1999))
        assertNull(row.recallPhoto(offer, 2000))
    }
}
