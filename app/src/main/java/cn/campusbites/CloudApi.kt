package cn.campusbites

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.JsonReader
import android.util.JsonToken
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Restaurant
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import java.io.ByteArrayOutputStream
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.io.StringReader
import java.net.Proxy
import java.net.SocketTimeoutException
import java.net.URL
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.util.zip.GZIPInputStream
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

class CloudError(val status: Int, val code: String, val detail: JSONObject = JSONObject()) : Exception(code)

internal data class MediaRef(
    val url: String, val hash: String, val width: Int, val height: Int,
    val kind: String, val author: String, val license: String
)

object CloudApi {
    private const val RESPONSE_LIMIT = 8 * 1024 * 1024
    private const val IMAGE_LIMIT = 4 * 1024 * 1024
    private val cache = object : LruCache<MediaRef, Bitmap>(12 * 1024 * 1024) {
        override fun sizeOf(key: MediaRef, value: Bitmap) = value.allocationByteCount
    }
    private val route = Regex("""/(?:health|v[12](?:/[A-Za-z0-9_-]+)+)""")
    private val imagePath = Regex("""/v2/media/[A-Za-z0-9_-]{1,128}/([1-9][0-9]*)/([0-9a-f]{64})""")
    internal var generation by mutableLongStateOf(0L)
        private set

    @Synchronized
    fun clear() {
        generation++
        cache.evictAll()
    }

    internal fun ensureCurrent(start: Long) {
        if (start != generation) throw CloudError(0,"superseded")
    }

    internal fun menuPath(path: String, course: Boolean): String =
        if (!course) path else path + (if ('?' in path) "&" else "?") + "cbMenu=course-v1"

    internal fun endpoint(path: String): URL {
        if (!route.matches(path.substringBefore('?')) || path.any { it.code < 33 || it=='#' || it=='\\' })
            throw CloudError(0,"bad_path")
        return URL(BuildConfig.API_ROOT + path.drop(1))
    }

    /** Retry only interrupted anonymous reads, never a response code, TLS trust failure or mutation. */
    internal fun <T> retry(anonymousGet: Boolean, read: () -> T): T {
        val attempts = if (anonymousGet) 3 else 1
        for (index in 1..attempts) {
            try {
                return read()
            } catch (_: SSLHandshakeException) {
                throw CloudError(0,"tls")
            } catch (_: SSLPeerUnverifiedException) {
                throw CloudError(0,"tls")
            } catch (_: SocketTimeoutException) {
                throw CloudError(0,"timeout")
            } catch (_: IOException) {
                if (index == attempts) throw CloudError(0,"connection")
            }
        }
        throw CloudError(0,"connection")
    }

    internal fun readBytes(input: InputStream, expected: Long, max: Int): ByteArray {
        if (expected > max) throw CloudError(0,"oversized")
        val result = ByteArrayOutputStream()
        val buffer = ByteArray(16384)
        while (true) {
            val n = input.read(buffer)
            if (n == -1) break
            if (n <= 0) throw EOFException()
            if (n > max-result.size()) throw CloudError(0,"oversized")
            result.write(buffer,0,n)
        }
        if (expected>=0 && result.size().toLong()!=expected) throw EOFException()
        return result.toByteArray()
    }

    private fun parse(reader: JsonReader, depth: Int = 0): Any {
        require(depth < 48)
        return when (reader.peek()) {
            JsonToken.BEGIN_OBJECT -> JSONObject().apply {
                reader.beginObject()
                while (reader.hasNext()) {
                    val name = reader.nextName()
                    require(!has(name))
                    put(name,parse(reader,depth+1))
                }
                reader.endObject()
            }
            JsonToken.BEGIN_ARRAY -> JSONArray().apply {
                reader.beginArray()
                while (reader.hasNext()) put(parse(reader,depth+1))
                reader.endArray()
            }
            JsonToken.STRING -> reader.nextString()
            JsonToken.BOOLEAN -> reader.nextBoolean()
            JsonToken.NUMBER -> {
                val n = reader.nextString()
                n.toIntOrNull() ?: n.toLongOrNull() ?: n.toDouble().also { require(it.isFinite()) }
            }
            JsonToken.NULL -> { reader.nextNull(); JSONObject.NULL }
            else -> throw IOException()
        }
    }

    internal fun decode(bytes: ByteArray, status: Int): JSONObject {
        val obj = try {
            val string = Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString()
            JsonReader(StringReader(string)).use { reader ->
                val data = parse(reader) as JSONObject
                require(reader.peek()==JsonToken.END_DOCUMENT)
                data
            }
        } catch (_: Exception) {
            if (status !in 200..299) throw CloudError(status,"http_error")
            throw CloudError(0,"invalid_response")
        }
        if (status !in 200..299) throw CloudError(status,obj.optString("error","http_error"),obj)
        return obj
    }

    private fun exchange(path: String, body: ByteArray?, token: String?, image: Boolean, method:String="POST"): ByteArray {
        val c = endpoint(menuPath(path, BuildConfig.COURSE_MENU && !image)).openConnection(Proxy.NO_PROXY) as HttpsURLConnection
        try {
            c.useCaches = false
            c.instanceFollowRedirects = false
            c.connectTimeout = 4500
            c.readTimeout = when(path){"/v2/order-import"->26000; "/v2/ai/meal"->19000; "/v2/ai/tools"->38000; else->10000}
            c.setRequestProperty("Accept",if (image) "image/jpeg" else "application/json")
            c.setRequestProperty("Accept-Encoding",if (image) "identity" else "gzip")
            c.setRequestProperty("Cache-Control","no-store")
            if (token != null) {
                if (token.isBlank() || token.any { it.code !in 33..126 }) throw CloudError(0,"invalid_session")
                c.setRequestProperty("Authorization","Bearer $token")
            }
            if (body != null) {
                c.requestMethod = method
                c.doOutput = true
                c.setFixedLengthStreamingMode(body.size)
                c.setRequestProperty("Content-Type","application/json; charset=utf-8")
                c.outputStream.use { it.write(body) }
            }
            val status = c.responseCode
            if (status < 100) throw EOFException()
            if (status !in 200..299) {
                val bytes = try {
                    c.errorStream?.use { readBytes(it,c.contentLengthLong,RESPONSE_LIMIT) }
                } catch (_: Exception) { null }
                decode(bytes ?: ByteArray(0),status)
                throw CloudError(status,"http_error")
            }
            val mime = c.contentType?.substringBefore(';')?.trim()
            if (mime != (if (image) "image/jpeg" else "application/json")) throw CloudError(0,"invalid_response")
            val max = if (image) IMAGE_LIMIT else RESPONSE_LIMIT
            val raw = c.inputStream.use { readBytes(it,c.contentLengthLong,max) }
            return when (c.contentEncoding?.lowercase()) {
                null, "identity" -> raw
                "gzip" -> GZIPInputStream(raw.inputStream()).use { readBytes(it,-1,max) }
                else -> throw CloudError(0,"invalid_encoding")
            }
        } finally {
            c.disconnect()
        }
    }

    /** Blocking. Caller owns dispatch and the per-screen request sequence. */
    fun call(path: String, body: JSONObject? = null, token: String? = null, method:String="POST"): JSONObject {
        if(method!="POST" && (method !in setOf("PUT","DELETE") || body==null || token==null ||
            !path.startsWith("/v2/reviews/")))throw CloudError(0,"invalid_request")
        val start = generation
        val bytes = if (body == null) null else {
            val encoded: String? = body.toString()
            encoded?.toByteArray(Charsets.UTF_8) ?: throw CloudError(0,"invalid_request")
        }
        return try {
            val reply = retry(body==null && token==null) {
                ensureCurrent(start)
                exchange(path,bytes,token,false,method)
            }
            decode(reply,200)
        } finally {
            ensureCurrent(start)
        }
    }

    // Never round a server revision, grant boundary or image size to another valid value.
    private fun JSONObject.mediaNumber(key: String): Long? = when (val number = opt(key)) {
        is Long -> number
        is Int -> number.toLong()
        else -> null
    }

    private fun JSONObject.dimension(key: String) =
        mediaNumber(key)?.takeIf { it in 1L..4096L }?.toInt() ?: 0

    internal fun photoRef(media: JSONObject?, pixels:Int=0, now:Long=0): MediaRef? {
        if (media == null) return null
        val path = media.optString("url")
        val match = imagePath.matchEntire(path) ?: return null
        val offer=path.split('/')[3]
        val expires=if (media.isNull("validUntil")) 0L else media.mediaNumber("validUntil") ?: return null
        val captured=media.mediaNumber("capturedAt") ?: 0L
        if (media.has("offerId") && media.s("offerId")!=offer) return null
        if (!media.isNull("validUntil") && expires<=now) return null
        val permitted=when(media.s("kind")){
            "本店实拍"->media.s("status")=="approved" && media.s("offerId")==offer &&
                media.s("source")=="用户自摄" && media.s("terms")=="仅授权食间展示" &&
                media.s("license")=="作者授权" && captured in 1 until expires &&
                (now==0L || captured<=now)
            "同款参考"->listOf("source","terms").all{media.s(it).startsWith("https://")}
            else->false
        }
        if (!permitted || media.mediaNumber("revision")?.toString()!=match.groupValues[1] ||
            media.optString("sha256")!=match.groupValues[2] ||
            media.optString("status","approved")!="approved" ||
            listOf("author","kind","license").any { media.isNull(it) || media.optString(it).isBlank() }) return null
        val w = media.dimension("width")
        val h = media.dimension("height")
        if (w !in 1..4096 || h !in 1..4096 || w.toLong()*h > 4_194_304L) return null
        val original=MediaRef(path,match.groupValues[2],w,h,media.optString("kind"),
            media.optString("author"),media.optString("license"))
        if(pixels<=0 || pixels>=w)return original
        val options=media.optJSONArray("variants")?:return original
        return (0 until options.length()).mapNotNull { index->
            val row=options.optJSONObject(index)?:return@mapNotNull null
            val sha=row.s("sha256")
            val url=row.s("url")
            val width=row.dimension("width")
            val height=row.dimension("height")
            if(width !in pixels until w || height !in 1..h ||
                url!=path.substringBeforeLast('/')+"/"+sha || !imagePath.matches(url)) null
            else original.copy(url=url,hash=sha,width=width,height=height)
        }.minByOrNull{it.width}?:original
    }

    internal fun checkedImage(ref: MediaRef, bytes: ByteArray): Bitmap? {
        val hash = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        if (ref.hash!=hash) return null
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes,0,bytes.size,options)
        if (options.outWidth!=ref.width || options.outHeight!=ref.height || options.outMimeType!="image/jpeg")
            return null
        return BitmapFactory.decodeByteArray(bytes,0,bytes.size)
    }

    internal fun image(ref: MediaRef, start: Long): Bitmap? {
        synchronized(this) {
            ensureCurrent(start)
            cache.get(ref)?.let { return it }
        }
        val bytes = retry(true) {
            ensureCurrent(start)
            exchange(ref.url,null,null,true)
        }
        val decoded = checkedImage(ref,bytes) ?: return null
        synchronized(this) {
            ensureCurrent(start)
            cache.put(ref,decoded)
        }
        return decoded
    }
}

internal val LocalServerTime=staticCompositionLocalOf { 0L }
internal val LocalSnapshotStart=staticCompositionLocalOf { -1L }

/** One alarm per visible grant. Scrolling back to the row must not restart its lifetime.
 * Anchor to the start of the bootstrap request, so time spent fetching is not added back. */
@Composable
internal fun photoTime(media: JSONObject?): Long {
    val server = LocalServerTime.current
    val end = media?.optLong("validUntil") ?: 0L
    if (end <= server || end <= 0L) return server
    if (server <= 0L || end > Long.MAX_VALUE / 1000L) return end
    val origin = LocalSnapshotStart.current.takeIf { it >= 0L }
        ?: remember(server) { android.os.SystemClock.elapsedRealtime() }
    fun remaining() = (end - server) * 1000L -
        (android.os.SystemClock.elapsedRealtime() - origin).coerceAtLeast(0L)
    var expired by remember(server, origin, end) { mutableStateOf(remaining() <= 0L) }
    LaunchedEffect(server, origin, end) {
        kotlinx.coroutines.delay(remaining().coerceAtLeast(0L))
        expired = true
    }
    return if (expired || remaining() <= 0L) end else server
}

@Composable
fun CloudPhoto(media: JSONObject?, modifier: Modifier = Modifier) {
    BoxWithConstraints(modifier.clip(RoundedCornerShape(12.dp)).background(MaterialTheme.colorScheme.surfaceVariant),
        contentAlignment=Alignment.Center) {
    val now=photoTime(media)
    val ref = CloudApi.photoRef(media,constraints.maxWidth,now)
    val epoch = CloudApi.generation
    var photo by remember(ref,epoch) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(ref,epoch) {
        if (ref != null) {
            val result = withContext(Dispatchers.IO) {
                try { CloudApi.image(ref,epoch) } catch (_: CloudError) { null }
            }
            if (epoch==CloudApi.generation) photo = result
        }
    }
        val bitmap = photo
        if (bitmap!=null && ref!=null) {
            Image(bitmap.asImageBitmap(),ref.kind+" · "+ref.author+" · "+ref.license,
                Modifier.matchParentSize(),contentScale=ContentScale.Crop)
            val style=MaterialTheme.typography.labelSmall
            val em=with(androidx.compose.ui.platform.LocalDensity.current){style.fontSize.toDp()}
            val tight=maxWidth < em*4.2f+16.dp
            val caption=if(!tight)ref.kind else when(ref.kind){
                "同款参考"->"参考"
                "本店实拍"->"实拍"
                else->ref.kind
            }
            Text(caption,Modifier.align(Alignment.BottomStart).padding(if(tight)2.dp else 4.dp)
                .background(Color.Black.copy(alpha=0.66f),RoundedCornerShape(5.dp))
                .padding(horizontal=if(tight)2.dp else 4.dp,vertical=1.dp),color=Color.White,
                style=style)
        } else {
            Icon(Icons.Outlined.Restaurant,"暂无图片",Modifier.size(23.dp),
                tint=MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
