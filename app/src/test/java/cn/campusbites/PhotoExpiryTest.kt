package cn.campusbites

import android.graphics.Bitmap
import android.util.LruCache
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.After
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class PhotoExpiryTest {
    @get:Rule val ui = createComposeRule()
    @After fun cleanup() = CloudApi.clear()

    @Test fun expiredReferenceCannotOfferAReportWhileRefreshIsDelayed() {
        val hash="b".repeat(64)
        val grant=obj("url" to "/v2/media/test/1/$hash", "offerId" to "test",
            "sha256" to hash, "revision" to 1, "width" to 40, "height" to 30,
            "status" to "approved", "author" to "演练", "kind" to "同款参考",
            "source" to "https://example.org/test", "terms" to "https://example.org/terms",
            "license" to "CC0", "validUntil" to 1003)
        val offer = obj("id" to "test","media" to grant)
        val vm=Bites()
        ui.setContent {
            CompositionLocalProvider(LocalServerTime provides 1000L) { MealTheme { PhotoContribution(vm,offer) } }
        }
        ui.onNodeWithText("补充实拍或举报错图").assertIsDisplayed()
        ui.mainClock.advanceTimeBy(3500)
        ui.onNodeWithText("补充实拍或举报错图").assertDoesNotExist()
        ui.onNodeWithText("补充实拍").assertIsDisplayed()
    }

    @Test fun visiblePhotoExpiresWithoutRefreshOrAnotherRequest() {
        val hash = "a".repeat(64)
        val grant = obj("url" to "/v2/media/test/1/$hash", "offerId" to "test",
            "sha256" to hash, "revision" to 1, "width" to 40, "height" to 30,
            "status" to "approved", "author" to "演练", "kind" to "本店实拍",
            "source" to "用户自摄", "terms" to "仅授权食间展示", "license" to "作者授权",
            "capturedAt" to 950, "validUntil" to 1003)
        @Suppress("UNCHECKED_CAST")
        val cache = CloudApi::class.java.getDeclaredField("cache").apply { isAccessible = true }
            .get(CloudApi) as LruCache<MediaRef, Bitmap>
        val ref = requireNotNull(CloudApi.photoRef(grant,now=1000))
        cache.put(ref,Bitmap.createBitmap(40,30,Bitmap.Config.ARGB_8888))
        ui.setContent {
            CompositionLocalProvider(LocalServerTime provides 1000L) { MealTheme { CloudPhoto(grant) } }
        }
        val photo = hasContentDescription("本店实拍 · 演练 · 作者授权")
        ui.waitUntil(4000) { ui.onAllNodes(photo).fetchSemanticsNodes().isNotEmpty() }
        ui.onNode(photo).assertExists()
        ui.mainClock.advanceTimeBy(3500)
        ui.onNode(photo).assertDoesNotExist()
        ui.onNodeWithContentDescription("暂无图片").assertExists()
    }
}
