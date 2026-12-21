package cn.campusbites

import android.content.Context
import androidx.core.content.edit
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.*
import java.security.MessageDigest
import java.time.LocalDate

internal fun digestText(value: String): String = MessageDigest.getInstance("SHA-256")
    .digest(value.toByteArray()).joinToString("") { "%02x".format(it) }

internal fun accountNamespace(endpoint: String, uid: String) = digestText(endpoint + "|" + uid)

internal fun mutationId(auth: SyncSession, base: Long, json: String?): String {
    val method = if (json == null) "DELETE" else "PUT"
    return digestText(auth.accountId + ":" + method + ":" + base + ":" + json.orEmpty())
}

internal fun accountDataKey(user: String?, auth: SyncSession? = SyncClient.session): String = when {
    user == null -> "me:@guest"
    auth != null && auth.user == user -> "private:" + auth.accountId
    // Unauthenticated local-only identities (including fixtures) must never open an account file.
    else -> "local:" + accountNamespace(BuildConfig.SYNC_BASE, user)
}

internal enum class LegacyCopy { NONE, UNVERIFIED, MATCHED }

internal class SyncMetadata(context: Context) {
    private val prefs = context.getSharedPreferences("sync_versions", Context.MODE_PRIVATE)
    private val data = context.getSharedPreferences("capsule-v2", Context.MODE_PRIVATE)

    fun bind(auth: SyncSession) {
        val key = "binding:" + accountNamespace(auth.endpoint, auth.user)
        val old = prefs.getString(key, null)
        if (old != null && old != auth.uid) throw SyncError("identity_changed")
        prefs.edit { putString(key, auth.uid) }
        auth.appliedRevision = prefs.getLong("revision:" + auth.accountId, 0L)
        auth.lastDigest = prefs.getString("applied:" + auth.accountId, null)
    }

    fun applied(auth: SyncSession, revision: Long, snapshot: String) {
        val checksum = digestText(snapshot)
        prefs.edit {
            putLong("revision:" + auth.accountId, revision)
            putString("applied:" + auth.accountId, checksum)
        }
        auth.lastDigest = checksum
        auth.appliedRevision = revision
        auth.remoteRevision = revision
    }

    fun legacy(auth: SyncSession): LegacyCopy {
        if (prefs.getBoolean("reviewed:" + auth.accountId, false) || !data.contains("me:" + auth.user))
            return LegacyCopy.NONE
        return if (prefs.getString("owner_" + auth.user, null) == auth.uid) LegacyCopy.MATCHED
            else LegacyCopy.UNVERIFIED
    }

    fun legacyData(auth: SyncSession): String {
        if (legacy(auth) != LegacyCopy.MATCHED) throw SyncError("identity_changed")
        return data.getString("me:" + auth.user, null) ?: throw SyncError("bad_snapshot")
    }

    fun reviewed(auth: SyncSession) {
        prefs.edit { putBoolean("reviewed:" + auth.accountId, true) }
    }
}

private val emptySnapshot = codec.encodeToString(Personal())
internal fun backupStatus(auth: SyncSession, snapshot: String): String {
    val changed = if (auth.lastDigest == null) snapshot != emptySnapshot else digestText(snapshot) != auth.lastDigest
    return when {
        auth.appliedRevision != auth.remoteRevision && changed -> "本机待备份 · 两端版本不同"
        auth.appliedRevision != auth.remoteRevision -> "两端版本不同，请先核对"
        changed && snapshot == emptySnapshot -> "本机已清空 · 云端未变"
        changed -> "有改动待备份"
        auth.appliedRevision == 0L -> "尚未备份"
        else -> "本机与上次同步一致"
    }
}

// Validate the entire versioned document *before* applying any field. Unknown fields must not
// silently disappear when the data is subsequently re-uploaded from an older client.
internal fun parsePersonal(raw: String): Personal {
    fun checkId(id: String) = id.isNotBlank() && id.length <= 128
    val root = Json.parseToJsonElement(raw).jsonObject
    require(root.keys.containsAll(listOf("version","profile","favorites","blocked","meals","history")))
    require(root.getValue("version") == JsonPrimitive(1))
    require(root.getValue("meals").jsonArray.all { "id" in it.jsonObject && "at" in it.jsonObject })
    val item = Json.decodeFromJsonElement<Personal>(root)
    require(item.valid())
    with(item.profile) {
        require(campus in setOf("粤海","丽湖") && place.length <= 120)
        require(likes.all { it in flavors } && avoids.all { it in allergens })
        require(spice in setOf("","不辣","微辣","爱辣"))
    }
    require(item.favorites.all(::checkId) && item.blocked.all(::checkId))
    for (m in item.meals) {
        require(checkId(m.id) && (m.offer.isEmpty() || checkId(m.offer)))
        require(m.at >= 0 && m.comment.length <= 120 && m.location.length <= 256)
        require(m.rating in setOf("","喜欢","一般","不喜欢"))
        require(m.note in setOf("","太油","太辣","分量少","刚刚好"))
        require(m.action in setOf("","仅记录","只避开这道菜","以后少油"))
        require(m.action != "只避开这道菜" || m.offer.isNotEmpty())
        require(m.source.isNotBlank() && m.source.length <= 120)
    }
    require(item.history.size <= 60)
    for (h in item.history) {
        LocalDate.parse(h.day)
        require(h.period in periods && h.ids.isNotEmpty() && h.ids.all(::checkId))
        require(h.ids.distinct().size == h.ids.size && (h.chosen.isEmpty() || h.chosen in h.ids))
    }
    return item
}

internal fun checkedSnapshot(raw: String): Personal = try {
    parsePersonal(raw)
} catch (_: Exception) {
    throw SyncError("bad_snapshot")
}

internal fun restorePreview(local: Personal, remote: Personal?): String {
    if (remote == null) return "云端记录已删除。确认后将清空本机账号的全部个人资料和 " + local.meals.size + " 条就餐记录。"
    fun counts(p: Personal) = listOf(p.favorites.size, p.blocked.size, p.meals.size,
        p.meals.count { it.comment.isNotBlank() }, p.meals.count { it.action.isNotBlank() && it.action != "仅记录" },
        p.history.size)
    val before = counts(local)
    val after = counts(remote)
    val rows = listOf("收藏", "避雷", "就餐", "短评", "反馈偏好", "推荐历史").mapIndexed { i, label ->
        label + "　" + before[i] + " → " + after[i]
    }
    val profile = if (local.profile == remote.profile) "口味档案一致" else "将替换口味档案（含忌口、预算和常用食堂）"
    return "本机 → 即将恢复的副本\n" + rows.joinToString("\n") + "\n" + profile
}
