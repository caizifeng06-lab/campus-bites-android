package cn.campusbites

import android.content.Context
import androidx.core.content.edit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URL
import java.security.MessageDigest

/** All bridge calls are made on the main thread, in the signed-in user's own namespace. */
interface SyncBridge {
    val currentUser: String?
    val isMaintainer: Boolean
    fun exportPrivate(): String
    fun importPrivate(json: String): Boolean
    fun switchAccount(user: String?, maintainer: Boolean)
    fun clearPrivate()
}

// No serializable credential, saved state, or token on disk. Launching a fresh process starts as a guest.
internal class SyncSession(
    val user: String, val uid: String, val maintainer: Boolean, val token: String,
    var remoteRevision: Long
)

internal class SyncError(val code: String, val revision: Long = -1) : IOException(code)
internal data class RemoteData(val revision: Long, val json: String?)

internal object SyncClient {
    private const val URL_BASE = BuildConfig.SYNC_BASE
    var session: SyncSession? = null

    private suspend fun request(
        path: String, method: String, auth: SyncSession? = null, input: JSONObject? = null
    ): JSONObject = withContext(Dispatchers.IO) {
        val connection = URL(URL_BASE + path).openConnection(Proxy.NO_PROXY) as HttpURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.connectTimeout = 4000
            connection.readTimeout = 12000
            connection.requestMethod = method
            if (auth != null) connection.setRequestProperty("Authorization", "Bearer " + auth.token)
            if (input != null) {
                val bytes = input.toString().toByteArray()
                if (bytes.size > 2 * 1024 * 1024) throw SyncError("too_large")
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                connection.setFixedLengthStreamingMode(bytes.size)
                connection.outputStream.use { it.write(bytes) }
            }
            val status = connection.responseCode
            if (status == 429) throw SyncError("rate_limited")
            if (status == 413) throw SyncError("too_large")
            val stream = if (status == 200) connection.inputStream else connection.errorStream
            val result = JSONObject(stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: "{}")
            if (status != 200) throw SyncError(result.optString("error"), result.optLong("revision", -1))
            result
        } finally {
            connection.disconnect()
        }
    }

    suspend fun authenticate(user: String, password: String, register: Boolean): SyncSession {
        if (!user.matches(Regex("[a-z0-9_]{3,24}"))) throw SyncError("bad_username")
        if (password.length !in 8..128 || password.isBlank()) throw SyncError("bad_password")
        val response = request(if (register) "register" else "login", "POST",
            input = JSONObject().put("user", user).put("password", password))
        check(response.getString("user") == user)
        return SyncSession(user, response.getString("uid"),
            response.getString("role") == "maintainer", response.getString("token"),
            response.getLong("revision"))
    }

    suspend fun logout(auth: SyncSession) {
        request("logout", "POST", auth, JSONObject())
    }

    suspend fun download(auth: SyncSession): RemoteData {
        val response = request("data/" + auth.user, "GET", auth)
        check(response.has("data"))
        return RemoteData(response.getLong("revision"),
            if (response.isNull("data")) null else response.getString("data"))
    }

    /** Repeat the same mutation after a lost reply using the same id, including after a restart. */
    suspend fun upload(auth: SyncSession, base: Long, json: String?): Long {
        val method = if (json == null) "DELETE" else "PUT"
        val id = MessageDigest.getInstance("SHA-256")
            .digest((auth.uid + ":" + method + ":" + base + ":" + json.orEmpty()).toByteArray())
            .joinToString("") { "%02x".format(it) }
        val input = JSONObject().put("requestId", id).put("base", base)
        if (json != null) input.put("data", json)
        return request("data/" + auth.user, method, auth, input).getLong("revision")
    }
}

/** Store only an opaque account identifier and the last *applied* version, never the login head. */
internal class SyncMetadata(context: Context) {
    private val prefs = context.getSharedPreferences("sync_versions", Context.MODE_PRIVATE)

    fun bind(auth: SyncSession) {
        val key = "owner_" + auth.user
        val old = prefs.getString(key, null)
        if (old != null && old != auth.uid) throw SyncError("identity_changed")
        prefs.edit { putString(key, auth.uid) }
    }

    fun version(auth: SyncSession): Long = prefs.getLong(auth.uid, 0L)

    fun applied(auth: SyncSession, revision: Long) {
        prefs.edit { putLong(auth.uid, revision) }
        auth.remoteRevision = revision
    }
}
