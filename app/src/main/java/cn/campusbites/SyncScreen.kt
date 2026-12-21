package cn.campusbites

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException

private val syncGreen = Color(0xFF08624F)
private val syncHint = Color(0xFF566763)
private val syncRed = Color(0xFFAA372B)
private const val scopeText = "口味档案（含偏好和忌口）、收藏、避雷、就餐、反馈及推荐历史"

private enum class IntentSync(val title: String, val detail: String) {
    UPLOAD("备份到账号", "将本机账号的" + scopeText + "上传至当前同步目标，整体替换服务器上的副本。请勿上传真实个人资料。"),
    RESTORE("恢复到本机", "用账号最新的" + scopeText + "整体覆盖本机账号数据。未备份的改动会丢失。若服务器已有删除记录，本机副本也会清除。"),
    MIGRATE("复制旧版副本", "仅复制旧版中经 UID 核对的本机记录，覆盖当前账号本机副本。请确认旧版属于当前环境。原副本继续保留，不会自动上传。"),
    CLEAR("移除本机副本", "清除当前身份在本机的" + scopeText + "。不会删除服务器上的备份，之后仍可恢复。"),
    ERASE("删除两端数据", "永久删除当前账号在本机和服务器上的" + scopeText + "。保留登录账号和其他用户的数据。其他设备需联网恢复最新状态。")
}

private fun friendlyError(error: Exception): String {
    if (error is java.net.SocketTimeoutException) return "请求超时，结果尚未确认。请保持内容不变后重试。"
    val sync = error as? SyncError
    return when (sync?.code) {
        "bad_username" -> "请用 3–24 位小写字母、数字或下划线作为账号。"
        "bad_password" -> "密码需为 8–128 位，不能全为空格。"
        "username_taken" -> "该账号已注册，请登录或换一个账号。"
        "login_failed" -> "账号或密码不正确。"
        "session_expired" -> "登录已过期，请重新登录。本机账号数据已保留。"
        "identity_changed" -> "服务器上的同名账号已变更。为保护旧副本，请另选账号。"
        "changed", "request_id_reused" -> "版本冲突。服务器已更新至第 " + sync.revision + " 版。本机未被覆盖，请核对后恢复最新版本。"
        "too_large" -> "备份超过 2 MB，未上传。"
        "bad_snapshot" -> "备份内容无法读取，本机未被覆盖。"
        "local_changed" -> "操作期间本机数据发生变化，已保留当前内容。请重新核对后再操作。"
        "forbidden" -> "无权操作这个账号。"
        "storage_unavailable" -> "开发服务暂时无法保存，请稍后重试。"
        "rate_limited" -> "操作过于频繁，请稍后重试。"
        else -> if (error is IOException) "连接未完成。本机数据可继续使用。请检查网络和同步服务，保持内容不变后重试。" else "无法处理同步内容，请检查应用和服务版本。"
    }
}

@Composable
private fun SyncNote(value: String, color: Color = syncHint) {
    Text(value, fontSize = 12.sp, lineHeight = 18.sp, color = color)
}

@Composable
private fun SyncButton(text: String, enabled: Boolean, modifier: Modifier = Modifier, click: () -> Unit) {
    Button(onClick = click, modifier = modifier, enabled = enabled,
        colors = ButtonDefaults.buttonColors(containerColor = syncGreen),
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp)) {
        Text(text, fontSize = 13.sp)
    }
}


private val target = if (BuildConfig.SYNC_BASE.startsWith("https:")) "课程云端 · HTTPS" else "模拟器本地 · HTTP 明文"

@Composable
fun AccountSummary(bridge: SyncBridge) {
    val session = SyncClient.session?.takeIf { it.user == bridge.currentUser }
    if (session != null) {
        val raw = bridge.exportPrivate()
        val status = remember(session, raw, session.lastDigest, session.remoteRevision) { backupStatus(session, raw) }
        Space(8)
        SyncNote(target + " · 已同步版本 " + session.appliedRevision + " · " + status, syncGreen)
        SyncNote("备份范围　" + scopeText)
    } else if (SyncClient.expiredUser != null) {
        SyncNote("原账号已过期，请重新登录。", syncRed)
    }
}

private class Pending(
    val action: IntentSync,
    val before: String,
    val preview: String = "",
    val remote: RemoteData? = null
)

@Composable
fun SyncScreen(bridge: SyncBridge) {
    val context = LocalContext.current.applicationContext
    val metadata = remember(context) { SyncMetadata(context) }
    val scope = rememberCoroutineScope()
    val expired = SyncClient.expiredUser
    val session = SyncClient.session?.takeIf { it.user == bridge.currentUser }
    var account by remember(expired) { mutableStateOf(expired.orEmpty()) }
    var password by remember(session) { mutableStateOf("") }
    var visible by remember(session) { mutableStateOf(false) }
    var register by remember(session) { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf("") }
    var warning by remember { mutableStateOf(false) }
    var dialog by remember(session) { mutableStateOf<Pending?>(null) }
    var legacy by remember(session) { mutableStateOf(session?.let(metadata::legacy) ?: LegacyCopy.NONE) }

    fun runOperation(block: suspend () -> String) {
        if (busy) return
        busy = true
        notice = ""
        warning = false
        scope.launch {
            try {
                notice = block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e is SyncError && session != null) {
                    if (e.code == "session_expired") SyncClient.expire(bridge, session)
                    if (e.revision >= 0) session.remoteRevision = e.revision
                }
                notice = friendlyError(e)
                warning = true
            } finally {
                busy = false
            }
        }
    }

    fun signIn() {
        val login = account.trim()
        val secret = password
        visible = false
        runOperation {
            val auth = SyncClient.authenticate(login, secret, register)
            try {
                metadata.bind(auth)
            } catch (e: SyncError) {
                SyncClient.logout(auth)
                throw e
            }
            password = ""
            SyncClient.open(bridge, auth)
            "已进入独立账号空间。游客资料保留在本机，登录不会自动上传。"
        }
    }

    fun checkLocal(auth: SyncSession, before: String) {
        if (SyncClient.session !== auth || bridge.currentUser != auth.user || bridge.exportPrivate() != before)
            throw SyncError("local_changed")
        if (auth.expired()) throw SyncError("session_expired")
    }

    fun prepare(action: IntentSync) {
        val before = bridge.exportPrivate()
        if (action != IntentSync.RESTORE && action != IntentSync.MIGRATE) {
            dialog = Pending(action, before)
            return
        }
        val auth = session ?: return
        runOperation {
            val remote = if (action == IntentSync.MIGRATE) RemoteData(-1, metadata.legacyData(auth))
            else SyncClient.download(auth)
            checkLocal(auth, before)
            if (action == IntentSync.RESTORE) {
                if (remote.revision < auth.appliedRevision) throw SyncError("bad_snapshot")
                auth.remoteRevision = remote.revision
                if (remote.revision == 0L) return@runOperation "该账号还没有备份，本机未变动。"
            }
            val preview = restorePreview(checkedSnapshot(before), remote.json?.let(::checkedSnapshot))
            dialog = Pending(action, before, preview, remote)
            ""
        }
    }

    fun confirm(pending: Pending) {
        dialog = null
        runOperation {
            val action = pending.action
            if (bridge.exportPrivate() != pending.before) throw SyncError("local_changed")
            if (action == IntentSync.CLEAR) {
                bridge.clearPrivate()
                return@runOperation "已移除本机副本，服务器未变动。"
            }
            val auth = session ?: throw SyncError("session_expired")
            checkLocal(auth, pending.before)
            if (action == IntentSync.MIGRATE) {
                val raw = metadata.legacyData(auth)
                if (pending.remote?.json != raw || !bridge.importPrivate(raw)) throw SyncError("bad_snapshot")
                metadata.reviewed(auth)
                legacy = LegacyCopy.NONE
                return@runOperation "已复制旧版资料。原副本保留，未上传。"
            }
            if (action == IntentSync.RESTORE) {
                // Re-read after confirmation: another device may have deleted the backup during preview.
                val remote = SyncClient.download(auth)
                checkLocal(auth, pending.before)
                if (pending.remote != remote) throw SyncError("changed", remote.revision)
                if (remote.json == null) bridge.clearPrivate()
                else if (!bridge.importPrivate(remote.json)) throw SyncError("bad_snapshot")
                metadata.applied(auth, remote.revision, bridge.exportPrivate())
                return@runOperation if (remote.json == null) "已同步云端删除记录。" else "已恢复最新备份。"
            }
            val erase = action == IntentSync.ERASE
            val raw = if (erase) null else pending.before.also { checkedSnapshot(it) }
            val revision = SyncClient.upload(auth, auth.appliedRevision, raw)
            checkLocal(auth, pending.before)
            if (erase) bridge.clearPrivate()
            metadata.applied(auth, revision, bridge.exportPrivate())
            if (erase) "已删除两端的私人记录。" else "已备份当前账号。"
        }
    }

    Column(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(16.dp)).padding(vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(9.dp)) {
        SyncNote("同步目标　" + target)
        if (session == null) {
            if (expired != null) SyncNote("登录已过期，本机账号资料已保留。请重新登录。", syncRed)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("已有账号", "首次注册").forEachIndexed { index, label ->
                    Chip(label, chosen = register == (index == 1)) {
                        if (!busy) {
                            register = index == 1
                            visible = false
                            notice = ""
                        }
                    }
                }
            }
            SyncNote(if (register) "创建独立学生账号。注册成功后自动登录。" else "游客可离线使用，登录不会自动同步游客记录。")
            OutlinedTextField(account, { account = it }, Modifier.fillMaxWidth(),
                enabled = !busy, singleLine = true, label = { Text("账号", fontSize = 13.sp) },
                textStyle = LocalTextStyle.current.copy(fontSize = 13.sp),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii))
            OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), enabled = !busy,
                singleLine = true, label = { Text("密码", fontSize = 13.sp) },
                textStyle = LocalTextStyle.current.copy(fontSize = 13.sp),
                visualTransformation = if (visible) VisualTransformation.None else PasswordVisualTransformation(),
                trailingIcon = {
                    TextButton(enabled = !busy, onClick = { visible = !visible }) {
                        Text(if (visible) "隐藏" else "显示", fontSize = 12.sp)
                    }
                },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
            SyncNote("账号为 3–24 位小写字母、数字或下划线。密码为 8–128 位，请使用独立测试密码。")
            SyncButton(if (register) "注册并登录" else "登录", !busy, Modifier.fillMaxWidth()) { signIn() }
        } else {
            Text(session.user + if (bridge.isMaintainer) "  ·  目录维护者" else "  ·  学生",
                fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            SyncNote("仅手动同步" + scopeText + "。离线可记录，退出保留本机副本。")
            SyncNote("本机同步版本 " + session.appliedRevision + "  ·  上次获知的服务器版本 " + session.remoteRevision)
            SyncNote(backupStatus(session, bridge.exportPrivate()), syncGreen)
            if (session.appliedRevision != session.remoteRevision)
                SyncNote("若上次请求超时，请保持内容不变重试。新设备请先恢复备份。", syncRed)
            if (legacy == LegacyCopy.MATCHED) {
                SyncNote("旧版同名副本的 UID 一致。确认来源后可选择复制。", syncRed)
                Action("查看旧版副本", primary = false, enabled = !busy) { prepare(IntentSync.MIGRATE) }
            } else if (legacy == LegacyCopy.UNVERIFIED) {
                SyncNote("发现同名旧副本，无法确认所属环境和身份。请核对旧版服务与账号，原资料仍隔离保留。", syncRed)
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                SyncButton("备份到账号", !busy, Modifier.weight(1f)) { prepare(IntentSync.UPLOAD) }
                OutlinedButton(onClick = { prepare(IntentSync.RESTORE) }, enabled = !busy,
                    modifier = Modifier.weight(1f)) { Text("恢复到本机", color = syncGreen, fontSize = 13.sp) }
            }
            TextButton(enabled = !busy, onClick = {
                SyncClient.leave(bridge)
                account = ""
                runOperation {
                    withContext(NonCancellable) { SyncClient.logout(session).message }
                }
            }) { Text("退出账号", color = syncGreen, fontSize = 13.sp) }
        }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth(), color = syncGreen)
        if (notice.isNotEmpty()) SyncNote(notice, if (warning) syncRed else syncGreen)
        HorizontalDivider()
        Row {
            TextButton(enabled = !busy, onClick = { prepare(IntentSync.CLEAR) }) {
                Text("移除本机副本", color = syncRed, fontSize = 12.sp)
            }
            if (session != null) TextButton(enabled = !busy, onClick = { prepare(IntentSync.ERASE) }) {
                Text("删除两端数据", color = syncRed, fontSize = 12.sp)
            }
        }
    }
    dialog?.let { pending ->
        val action = pending.action
        AlertDialog(onDismissRequest = { dialog = null }, containerColor = Color.White,
            title = { Text(action.title, fontSize = 17.sp) },
            text = { Text(listOf(action.detail, pending.preview).filter { it.isNotEmpty() }.joinToString("\n\n"),
                fontSize = 13.sp, lineHeight = 20.sp) },
            confirmButton = { TextButton(onClick = { confirm(pending) }) {
                Text("确认" + action.title, color = if (action == IntentSync.UPLOAD) syncGreen else syncRed)
            } },
            dismissButton = { TextButton(onClick = { dialog = null }) { Text("取消") } })
    }
}
