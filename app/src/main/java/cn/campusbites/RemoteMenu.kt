package cn.campusbites

import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URI
import java.net.URL
import java.net.URLEncoder
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.UUID

private const val PAGE_SIZE = 100
private const val MAX_ITEMS = 5000
private const val MAX_PAGE_BYTES = 512 * 1024
private const val MAX_CACHE_BYTES = 6 * 1024 * 1024

@Serializable
internal data class MenuSnapshot(val version: String, val updatedAt: Long, val items: List<Offer>)

@Serializable
private data class MenuPage(
    val version: String, val offset: Int, val limit: Int, val total: Int, val items: List<Offer>
)

internal data class MenuQuery(
    val campus: String = "", val kind: String = "", val place: String = "", val q: String = ""
) {
    fun path(offset: Int): String {
        val params = mapOf("campus" to campus, "kind" to kind, "place" to place, "q" to q)
        return buildString {
            append("menus?limit=$PAGE_SIZE&offset=$offset")
            for ((name, value) in params) if (value.isNotBlank()) {
                require(value.length <= 80)
                append("&$name=" + URLEncoder.encode(value.trim(), "UTF-8"))
            }
        }
    }
}

/** Only refresh() replaces the offline copy. Discovery filters the latest full list locally,
 * so a response is never tied to an old search or the currently selected campus.
 * All three operations are blocking and belong on Dispatchers.IO. */
internal class RemoteMenu(
    private val directory: File,
    private val request: (String) -> String = ::getPublicPage
) {
    private val cache = File(directory, "public-menu-v1-" + UUID.nameUUIDFromBytes(
        BuildConfig.SYNC_BASE.toByteArray()
    ) + ".json")

    fun cached(): MenuSnapshot? {
        if (cache.length() !in 1L..MAX_CACHE_BYTES.toLong()) return null
        return try {
            val snapshot = codec.decodeFromString<MenuSnapshot>(cache.readText())
            require(snapshot.updatedAt > 0 && snapshot.version.isNotBlank())
            require(snapshot.items.size in 1..MAX_ITEMS)
            require(snapshot.items.distinctBy { it.id }.size == snapshot.items.size)
            snapshot.items.forEach(::checkPublicRow)
            snapshot
        } catch (_: Exception) {
            null // AppState falls back to the bundled catalog.
        }
    }

    fun query(filter: MenuQuery): MenuSnapshot {
        fun page(offset: Int): MenuPage {
            val result = codec.decodeFromString<MenuPage>(request(filter.path(offset)))
            require(result.version.isNotBlank() && result.version.length <= 128)
            require(result.offset == offset && result.limit == PAGE_SIZE)
            require(result.total in offset..MAX_ITEMS)
            require(result.items.size == minOf(result.total - offset, PAGE_SIZE))
            return result
        }

        val first = page(0)
        val rows = linkedMapOf<String, Offer>()
        var current = first
        while (true) {
            require(current.version == first.version && current.total == first.total)
            for (item in current.items) {
                checkPublicRow(item)
                // The API counts distinct IDs. Overlapping pages indicate a missing row.
                require(rows.put(item.id, item) == null)
            }
            if (rows.size == first.total) break
            current = page(rows.size)
        }
        return MenuSnapshot(first.version, System.currentTimeMillis(), rows.values.toList())
    }

    fun refresh(): MenuSnapshot {
        val snapshot = query(MenuQuery())
        require(snapshot.items.isNotEmpty())
        val bytes = codec.encodeToString(snapshot).toByteArray()
        require(bytes.size <= MAX_CACHE_BYTES)
        val tmp = File.createTempFile("public-menu-", ".tmp", directory)
        try {
            tmp.outputStream().use { out ->
                out.write(bytes)
                out.fd.sync()
            }
            Files.move(tmp.toPath(), cache.toPath(), StandardCopyOption.ATOMIC_MOVE,
                StandardCopyOption.REPLACE_EXISTING)
        } finally {
            tmp.delete()
        }
        return snapshot
    }
}

private fun checkPublicRow(o: Offer) {
    require(UUID.fromString(o.id).toString() == o.id)
    require(o.kind == "校内" || o.kind == "周边")
    require(o.campus == "粤海" || o.campus == "丽湖")
    require(o.name.isNotBlank() && o.place.isNotBlank() && o.source.isNotBlank())
    require(o.price == null || o.price in 0.0..10000.0)
    val source = URI(o.url)
    require(source.scheme == "https" && !source.host.isNullOrBlank() && source.userInfo == null)
    // Public sources cannot assert availability, allergen safety or a local photo binding.
    require(o.status == "待核实" && o.revision == 0 && o.checked.isEmpty() && o.period.isEmpty())
    require(o.knownFree.isEmpty() && o.art == -1)
}

// A public GET has no session, bearer token or private backup attached.
// The emulator's HTTP bridge can close early. Retry only complete, read-only requests.
// Never append data to a partial response or retry an HTTP error returned by the server.
internal fun retryPublicRead(read:()->String):String {
    repeat(2) {
        try {
            return read()
        } catch (_:java.net.ProtocolException) {
            // A fixed-length stream ended before the declared number of bytes.
        } catch (_:java.io.EOFException) {
            // A truncated gzip member must be read from the beginning.
        } catch (_:java.net.SocketException) {
            // The emulator proxy reset an established stream.
        }
    }
    return read()
}

internal fun getPublicPage(path:String)=retryPublicRead { readPublicPage(path) }

private fun readPublicPage(path: String): String {
    val connection = URL(BuildConfig.SYNC_BASE + path).openConnection(Proxy.NO_PROXY) as HttpURLConnection
    try {
        connection.connectTimeout = 4000
        connection.readTimeout = 12000
        connection.instanceFollowRedirects = false
        connection.useCaches = false
        connection.setRequestProperty("Accept", "application/json")
        connection.setRequestProperty("Accept-Encoding","gzip")
        if(connection.url.protocol=="http") connection.setRequestProperty("Connection","close")
        check(connection.responseCode == 200)
        val stream=if(connection.contentEncoding.equals("gzip",true))
            java.util.zip.GZIPInputStream(connection.inputStream) else connection.inputStream
        return stream.use { input ->
            val bytes = ByteArrayOutputStream()
            val buffer = ByteArray(8192)
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                require(bytes.size() + n <= MAX_PAGE_BYTES)
                bytes.write(buffer, 0, n)
            }
            bytes.toString("UTF-8")
        }
    } finally {
        connection.disconnect()
    }
}
