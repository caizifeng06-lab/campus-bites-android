package cn.campusbites

import android.graphics.Bitmap
import android.graphics.Color
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.EOFException
import java.net.SocketException
import java.security.MessageDigest
import javax.net.ssl.SSLHandshakeException
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CloudApiTest {
    @Test fun onlyRelativePathsUnderCompiledTlsOrigin() {
        val path = "/v1/menus?offset=0&q=%E9%9D%A2"
        val origin = if (BuildConfig.DEBUG) "https://127.0.0.1:9443/" else "https://api.qianban.cloud/campus-bites/"
        assertEquals(origin + path.drop(1), CloudApi.endpoint(path).toString())
        for (bad in listOf("http://example.org", "/../admin", "//example.org/x", "/v1/%2e%2e/other",
            "/v1/menus#other", "/v1/menus\r\nX-Test: 1", "/v1\\evil", "/v1//test")) {
            assertThrows(CloudError::class.java) { CloudApi.endpoint(bad) }
        }
    }

    @Test fun anonymousReadOnlyRetriesTruncationNotErrors() {
        var calls = 0
        val result = CloudApi.retry(true) {
            when (++calls) {
                1 -> throw EOFException()
                2 -> throw SocketException()
                else -> "fresh response"
            }
        }
        assertEquals("fresh response", result)
        assertEquals(3, calls)
        fun verify(anonymous: Boolean, failure: Exception, count: Int, status: Int) {
            calls = 0
            val e = assertThrows(CloudError::class.java) {
                CloudApi.retry<Unit>(anonymous) { calls++; throw failure }
            }
            assertEquals(status, e.status)
            assertEquals(count, calls)
        }
        verify(true, EOFException(), 3, 0)
        verify(false, EOFException(), 1, 0)
        verify(true, SSLHandshakeException("fixture"), 1, 0)
        for (status in listOf(400,401,403,404,409,413,429,503)) {
            verify(true, CloudError(status, "test"), 1, status)
        }
    }

    @Test fun invalidBytesAndOversizedOrIncompleteRepliesAreNeverAccepted() {
        val ok = """{"name":"中文"}""".toByteArray()
        assertEquals("中文", CloudApi.decode(ok,200).getString("name"))
        val numeric = CloudApi.decode("""{"revision":10,"at":1797822000123}""".toByteArray(),200)
        assertTrue(numeric.get("revision") is Int)
        assertTrue(numeric.get("at") is Long)
        for (bad in listOf("{","{}junk","[]","", "null")) {
            val e = assertThrows(CloudError::class.java) { CloudApi.decode(bad.toByteArray(),200) }
            assertEquals(0,e.status)
        }
        assertThrows(CloudError::class.java) {
            CloudApi.decode(byteArrayOf(123,34,97,34,58,34,-128,34,125),200)
        }
        val error = assertThrows(CloudError::class.java) {
            CloudApi.decode("""{"error":"changed","revision":8}""".toByteArray(),409)
        }
        assertEquals("changed",error.code)
        assertEquals(8,error.detail.getInt("revision"))
        assertThrows(EOFException::class.java) {
            CloudApi.readBytes(ByteArrayInputStream(ok),ok.size.toLong()+1,1024)
        }
        assertThrows(CloudError::class.java) { CloudApi.readBytes(ByteArrayInputStream(ok),-1,2) }
    }

    @Test fun wrongHashVersionOrAttributionNeverLoadsAndClearingRejectsLateImages() {
        val raw = ByteArrayOutputStream()
        val bitmap = Bitmap.createBitmap(20,15,Bitmap.Config.ARGB_8888)
        bitmap.eraseColor(Color.GREEN)
        bitmap.compress(Bitmap.CompressFormat.JPEG,90,raw)
        val bytes = raw.toByteArray()
        val sha = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        val url = "/v2/media/offer-1/3/$sha"
        val media = JSONObject().put("url",url).put("revision",3).put("sha256",sha)
            .put("kind","同款参考").put("license","CC BY 4.0").put("author","fixture")
            .put("source","https://example.org/image").put("terms","https://creativecommons.org/licenses/by/4.0/")
            .put("width",20).put("height",15)
        val ref = requireNotNull(CloudApi.photoRef(media))
        assertEquals(20,CloudApi.checkedImage(ref,bytes)?.width)
        assertNull(CloudApi.checkedImage(ref,bytes + byteArrayOf(1)))
        assertNull(CloudApi.checkedImage(ref.copy(width=21),bytes))
        val old = CloudApi.generation
        CloudApi.clear()
        assertThrows(CloudError::class.java) { CloudApi.ensureCurrent(old) }
        for (bad in listOf("revision" to 5,"author" to "","license" to "","terms" to "file:///x",
            "url" to "https://example.org$url","sha256" to "f".repeat(64),"status" to "withdrawn")) {
            assertNull(CloudApi.photoRef(JSONObject(media.toString()).put(bad.first,bad.second)))
        }
    }
}
