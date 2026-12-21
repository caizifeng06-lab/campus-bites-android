package cn.campusbites

import android.graphics.Bitmap
import android.util.LruCache
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PhotoDeliveryTest {
    private val offer = "00000000-0000-4000-8000-000000000001"
    private fun image(width: Int, key: String, revision: Int = 3): J {
        val hash = key.repeat(64)
        return obj("width" to width, "height" to width * 3 / 4,
            "url" to "/v2/media/$offer/$revision/$hash", "sha256" to hash)
    }

    private fun reference(vararg variants: J, width: Int = 1920) = image(width, "a").apply {
        put("offerId", offer)
        put("revision", 3)
        put("status", "approved")
        put("author", "测试作者")
        put("kind", "同款参考")
        put("license", "CC0")
        put("source", "https://commons.wikimedia.org/wiki/File:Fixture.jpg")
        put("terms", "https://creativecommons.org/publicdomain/zero/1.0/deed.en")
        put("variants", A(variants.toList()))
    }

    @Test fun heroPicksSmallestExistingSufficientWidthEvenWhenUnsorted() {
        val medium = image(1440, "b")
        val thumb = image(500, "c")
        val wide = image(1680, "d")
        for (options in listOf(listOf(wide, thumb, medium), listOf(medium, wide, thumb))) {
            val row = reference(*options.toTypedArray())
            for ((pixels, expected) in listOf(200 to thumb, 500 to thumb, 1300 to medium,
                    1314 to medium, 1440 to medium, 1441 to wide, 1800 to row, 2500 to row)) {
                val ref = requireNotNull(CloudApi.photoRef(row, pixels, 1000))
                assertEquals(expected.s("url"), ref.url)
                assertEquals(expected.s("sha256"), ref.hash)
                assertEquals(expected.i("width"), ref.width)
                assertEquals("同款参考", ref.kind)
                assertEquals("测试作者", ref.author)
                assertEquals("CC0", ref.license)
            }
        }
    }

    @Test fun absentMiddleSizeAndInvalidVariantsNeverInventOrBorrowAnImage() {
        for (width in listOf(450, 500)) {
            val thumb = image(width, "c")
            val stale = image(1440, "b", revision = 2)
            val sibling = image(1440, "d").apply { put("url", s("url").replace(offer, "other")) }
            val broken = image(1440, "e").put("sha256", "f".repeat(64))
            val row = reference(thumb, stale, sibling, broken)
            assertEquals(row.s("url"), CloudApi.photoRef(row, 1314, 1000)?.url)
            assertEquals(thumb.s("url"), CloudApi.photoRef(row, 260, 1000)?.url)
            val low = reference(image(1440, "b"), width = width)
            val actual = requireNotNull(CloudApi.photoRef(low, 1314, 1000))
            assertEquals(width, actual.width)
            assertEquals(low.s("url"), actual.url)
        }
    }

    @Test fun smallPhotoStaysSmallAndUndecodableBytesFailEvenWithMatchingHash() {
        val original = Bitmap.createBitmap(240, 180, Bitmap.Config.ARGB_8888)
        val jpeg = ByteArrayOutputStream().use {
            assertTrue(original.compress(Bitmap.CompressFormat.JPEG, 88, it))
            it.toByteArray()
        }
        val upload = cleanPhoto(jpeg)
        assertNull(upload.thumb)
        fun digest(data: ByteArray) = MessageDigest.getInstance("SHA-256").digest(data)
            .joinToString("") { "%02x".format(it) }
        val ref = requireNotNull(CloudApi.photoRef(reference(width = 240), 1314, 1000))
        val decoded = requireNotNull(CloudApi.checkedImage(ref.copy(hash = digest(upload.jpeg)), upload.jpeg))
        assertEquals(240, decoded.width)
        assertEquals(180, decoded.height)
        val broken = "not a jpeg".toByteArray()
        assertNull(CloudApi.checkedImage(ref.copy(hash = digest(broken)), broken))
        assertNull(CloudApi.photoRef(reference(width = 3000), 1314, 1000))
    }

    @Test fun decodedCacheEvictsByBytesAndDropsAllImagesAtVersionChangeAndLogout() {
        // Inspect the real cache without adding a product API or opening a network connection.
        @Suppress("UNCHECKED_CAST")
        val cache = CloudApi::class.java.getDeclaredField("cache").apply { isAccessible = true }
            .get(CloudApi) as LruCache<MediaRef, Bitmap>
        val b = Bites()
        fun snapshot(version: Int) = Snapshot(
            obj("schema_version" to 2, "catalog_version" to 1, "media_version" to version,
                "config_version" to 1), MealScope("甲", "2026-12-21", "午餐"), J(), J(), emptyList()
        )
        fun put(key: String): MediaRef {
            val value = reference().apply {
                put("url", image(1920, key).s("url"))
                put("sha256", key.repeat(64))
            }
            val ref = requireNotNull(CloudApi.photoRef(value, 1314, 1000))
            val bitmap = Bitmap.createBitmap(ref.width, ref.height, Bitmap.Config.ARGB_8888)
            cache.put(ref, bitmap)
            assertSame(bitmap, cache.get(ref))
            assertEquals(bitmap.allocationByteCount, cache.size())
            return ref
        }
        CloudApi.clear()
        try {
            assertEquals(12 * 1024 * 1024, cache.maxSize())
            b.accept(snapshot(3))
            val first = put("b")
            put("c")
            assertNull(cache.get(first))
            val current = CloudApi.generation
            b.accept(snapshot(3))
            assertEquals(current, CloudApi.generation)
            assertTrue(cache.size() > 0)
            b.accept(snapshot(4))
            assertEquals(0, cache.size())
            assertThrows(CloudError::class.java) { CloudApi.ensureCurrent(current) }
            val next = CloudApi.generation
            put("d")
            b.logout()
            assertEquals(0, cache.size())
            assertThrows(CloudError::class.java) { CloudApi.ensureCurrent(next) }
        } finally {
            CloudApi.clear()
        }
    }
}
