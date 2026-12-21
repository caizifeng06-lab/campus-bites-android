package cn.campusbites

import androidx.compose.runtime.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.NoRouteToHostException
import java.net.Proxy
import java.net.URL
import java.net.UnknownHostException

interface SyncBridge {
    val currentUser: String?
    val isMaintainer: Boolean
    fun exportPrivate(): String
    fun importPrivate(json: String): Boolean
    fun switchAccount(user: String?, maintainer: Boolean)
    fun clearPrivate()
}

// Never put credentials in a serializable object, saved state or preferences.
internal class SyncSession(
    val user: String, val uid: String, val maintainer: Boolean, val token: String,
    revision: Long, val expires: Long, val endpoint: String = BuildConfig.SYNC_BASE
) {
    var remoteRevision by mutableLongStateOf(revision)
    var appliedRevision by mutableLongStateOf(0L)
    var lastDigest by mutableStateOf<String?>(null)
    val accountId = accountNamespace(endpoint, uid)
    fun expired() = expires <= System.currentTimeMillis() / 1000
}

internal class SyncError(val code: String, val revision: Long = -1) : IOException(code)
internal data class RemoteData(val revision: Long, val json: String?)

internal enum class LogoutResult(val message: String) {
    REVOKED("已退出，服务器已确认会话失效。"),
    EXPIRED("已在本机退出，原会话已失效。"),
    UNREACHABLE("已在本机退出。当前无法访问服务器，远端退出结果未知。"),
    UNKNOWN("已在本机退出。未收到有效确认，远端退出结果未知。")
}

internal suspend fun endRemoteSession(call: suspend () -> Unit): LogoutResult = try {
    call()
    LogoutResult.REVOKED
} catch (cancelled: CancellationException) {
    throw cancelled
} catch (e: Exception) {
    when {
        e is SyncError && e.code == "session_expired" -> LogoutResult.EXPIRED
        e is NoRouteToHostException || e is UnknownHostException -> LogoutResult.UNREACHABLE
        else -> LogoutResult.UNKNOWN
    }
}

internal object SyncClient {
    private const val URL_BASE = BuildConfig.SYNC_BASE
    var session by mutableStateOf<SyncSession?>(null)
    var expiredUser by mutableStateOf<String?>(null)
        private set

    fun open(bridge: SyncBridge, auth: SyncSession) {
        session = auth
        expiredUser = null
        bridge.switchAccount(auth.user, auth.maintainer)
    }

    fun leave(bridge: SyncBridge) {
        session = null
        expiredUser = null
        bridge.switchAccount(null, false)
    }

    fun expire(bridge: SyncBridge, auth: SyncSession): Boolean {
        if (session !== auth || bridge.currentUser != auth.user) return false
        leave(bridge)
        expiredUser = auth.user
        return true
    }

    fun expireIfNeeded(bridge: SyncBridge): Boolean {
        val auth = session ?: return false
        return auth.expired() && expire(bridge, auth)
    }

    internal suspend fun request(
        path: String, method: String, auth: SyncSession? = null, input: JSONObject? = null
    ): JSONObject = withContext(Dispatchers.IO) {
        if (auth != null && (auth.endpoint != URL_BASE || auth.expired())) throw SyncError("session_expired")
        val connection = URL(URL_BASE + path).openConnection(Proxy.NO_PROXY) as HttpURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.connectTimeout = 4000
            connection.readTimeout = 12000
            connection.requestMethod = method
            if (connection.url.protocol=="http") connection.setRequestProperty("Connection","close")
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
            if (status == 401) throw SyncError(if (auth == null) "login_failed" else "session_expired")
            if (status == 429) throw SyncError("rate_limited")
            if (status == 413) throw SyncError("too_large")
            val stream = if (status == 200) connection.inputStream else connection.errorStream
            val response = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }
            if (status != 200) {
                val error = runCatching { JSONObject(response.orEmpty()) }.getOrNull()
                throw SyncError(error?.optString("error") ?: "http_error", error?.optLong("revision", -1) ?: -1)
            }
            JSONObject(response.orEmpty())
        } finally {
            connection.disconnect()
        }
    }

    suspend fun authenticate(user: String, password: String, register: Boolean): SyncSession {
        if (!user.matches(Regex("[a-z0-9_]{3,24}"))) throw SyncError("bad_username")
        if (password.codePointCount(0, password.length) !in 8..128 || password.isBlank()) throw SyncError("bad_password")
        val response = request(if (register) "register" else "login", "POST",
            input = JSONObject().put("user", user).put("password", password))
        check(response.getString("user") == user)
        val auth = SyncSession(user, response.getString("uid"),
            response.getString("role") == "maintainer", response.getString("token"),
            response.getLong("revision"), response.getLong("expires"))
        check(auth.uid.matches(Regex("[0-9a-f]{32}")) && auth.token.isNotBlank() && auth.remoteRevision >= 0)
        if (auth.expired()) throw SyncError("session_expired")
        return auth
    }

    suspend fun logout(auth: SyncSession) = endRemoteSession {
        check(request("logout", "POST", auth, JSONObject()).getBoolean("ok"))
    }

    suspend fun download(auth: SyncSession): RemoteData {
        val response = request("data/" + auth.user, "GET", auth)
        val revision = response.getLong("revision")
        if (revision < 0 || !response.has("data")) throw SyncError("bad_snapshot")
        return RemoteData(revision, if (response.isNull("data")) null else response.getString("data"))
    }

    suspend fun upload(auth: SyncSession, base: Long, json: String?): Long {
        val method = if (json == null) "DELETE" else "PUT"
        val id = mutationId(auth, base, json)
        val input = JSONObject().put("requestId", id).put("base", base)
        if (json != null) input.put("data", json)
        val revision = request("data/" + auth.user, method, auth, input).getLong("revision")
        check(revision == base + 1L)
        return revision
    }
}
