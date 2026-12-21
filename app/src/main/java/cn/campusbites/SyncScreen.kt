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
    UPLOAD("备份到账号", "将本机账号的" + scopeText + "上传至课程测试服务，整体替换服务器上的副本。请勿上传真实个人资料。"),
    RESTORE("恢复到本机", "用账号最新的" + scopeText + "整体覆盖本机账号数据。未备份的改动会丢失。若服务器已有删除记录，本机副本也会清除。"),
    CLEAR("移除本机副本", "清除当前身份在本机的" + scopeText + "。不会删除服务器上的备份，之后仍可恢复。"),
    ERASE("删除两端数据", "永久删除当前账号在本机和服务器上的" + scopeText + "。保留登录账号和其他用户的数据。其他设备需联网恢复最新状态。")
}

private fun friendlyError(error: Exception): String {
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

@Composable
fun SyncScreen(bridge: SyncBridge) {
    val context = LocalContext.current.applicationContext
    val metadata = remember(context) { SyncMetadata(context) }
    val scope = rememberCoroutineScope()
    var account by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf("") }
    var warning by remember { mutableStateOf(false) }
    var dialog by remember { mutableStateOf<IntentSync?>(null) }
    val user = bridge.currentUser
    val session = SyncClient.session?.takeIf { it.user == user }
    var base by remember(user) { mutableLongStateOf(session?.let(metadata::version) ?: 0L) }
    var head by remember(user) { mutableLongStateOf(session?.remoteRevision ?: 0L) }

    fun leave() {
        SyncClient.session = null
        bridge.switchAccount(null, false)
        account = ""
        password = ""
        dialog = null
    }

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
                if (e is SyncError) {
                    if (e.code == "session_expired" && session != null && SyncClient.session === session) leave()
                    if (e.revision >= 0) {
                        head = e.revision
                        session?.remoteRevision = head
                    }
                }
                notice = friendlyError(e)
                warning = true
            } finally {
                busy = false
            }
        }
    }

    fun signIn(create: Boolean) {
        val login = account.trim().lowercase()
        val secret = password
        runOperation {
            val auth = SyncClient.authenticate(login, secret, create)
            metadata.bind(auth)
            password = ""
            SyncClient.session = auth
            bridge.switchAccount(auth.user, auth.maintainer)
            base = metadata.version(auth)
            head = auth.remoteRevision
            "已进入账号的独立空间。游客记录仍留在本机，登录不会自动上传。"
        }
    }

    fun execute(action: IntentSync) {
        dialog = null
        if (action == IntentSync.CLEAR) {
            bridge.clearPrivate()
            notice = "已移除本机副本，服务器未变动。"
            warning = false
            return
        }
        val auth = session ?: return
        val previous = bridge.exportPrivate()
        fun checkLocal() {
            if (bridge.currentUser != auth.user || SyncClient.session !== auth || bridge.exportPrivate() != previous)
                throw SyncError("local_changed")
        }
        runOperation {
            val revision: Long
            val status: String
            if (action == IntentSync.RESTORE) {
                val remote = SyncClient.download(auth)
                checkLocal()
                if (remote.revision == 0L) return@runOperation "该账号还没有备份，本机未变动。"
                when {
                    remote.json == null -> bridge.clearPrivate()
                    !bridge.importPrivate(remote.json) -> throw SyncError("bad_snapshot")
                }
                revision = remote.revision
                status = if (remote.json == null) "服务器已删除，已同步清除本机副本。" else "已恢复最新备份。"
            } else {
                val erase = action == IntentSync.ERASE
                revision = SyncClient.upload(auth, base, if (erase) null else previous)
                checkLocal()
                if (erase) bridge.clearPrivate()
                status = if (erase) "已删除两端的私人记录。" else "已备份当前账号。"
            }
            metadata.applied(auth, revision)
            base = revision
            head = revision
            status
        }
    }

    Column(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(16.dp)).padding(vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(9.dp)) {

        if (user == null) {
            Text("游客模式 · 仅保存在本机", fontSize = 13.sp, fontWeight = FontWeight.Medium)
            SyncNote("可离线使用，不会自动同步。注册后会打开独立空间，退出账号即可回到游客记录。")
            OutlinedTextField(account, { account = it }, Modifier.fillMaxWidth(),
                enabled = !busy, singleLine = true, label = { Text("账号", fontSize = 13.sp) },
                textStyle = LocalTextStyle.current.copy(fontSize = 13.sp),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii))
            OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), enabled = !busy,
                singleLine = true, label = { Text("测试密码 · 至少 8 位", fontSize = 13.sp) },
                textStyle = LocalTextStyle.current.copy(fontSize = 13.sp),
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
            val target = if (BuildConfig.SYNC_BASE.startsWith("https:")) "课程测试服务器（HTTPS）" else "模拟器本地服务（HTTP 明文）"
            SyncNote("账号用 3–24 位小写字母、数字或下划线。当前连接$target，请勿使用真实密码或敏感资料。")
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                SyncButton("登录", !busy, Modifier.weight(1f)) { signIn(false) }
                OutlinedButton(onClick = { signIn(true) }, enabled = !busy, modifier = Modifier.weight(1f)) {
                    Text("注册并登录", color = syncGreen, fontSize = 13.sp)
                }
            }
        } else {
            Text(user + if (bridge.isMaintainer) "  ·  目录维护者" else "  ·  学生",
                fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            SyncNote("仅手动同步，范围为" + scopeText + "。离线可读写本机副本。退出后保留本机数据。")
            if (session != null) {
                SyncNote("本机同步版本 $base  ·  上次获知的服务器版本 $head")
                if (base != head) SyncNote("两端版本不同。若上次请求超时，请重试原操作。新设备请先恢复备份。", syncRed)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    SyncButton("备份到账号", !busy, Modifier.weight(1f)) { dialog = IntentSync.UPLOAD }
                    OutlinedButton(onClick = { dialog = IntentSync.RESTORE }, enabled = !busy,
                        modifier = Modifier.weight(1f)) { Text("恢复到本机", color = syncGreen, fontSize = 13.sp) }
                }
            } else SyncNote("本地模式无法同步。请退出后重新登录。")
            TextButton(enabled = !busy, onClick = {
                leave()
                if (session != null) runOperation {
                    try {
                        withContext(NonCancellable) { SyncClient.logout(session) }
                        "已退出，回到游客空间。"
                    } catch (_: IOException) {
                        "已在本机退出。服务器暂时无法连接，原会话到期后自动失效。"
                    }
                } else notice = "已退出，回到游客空间。"
            }) { Text("退出账号", color = syncGreen, fontSize = 13.sp) }
        }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth(), color = syncGreen)
        if (notice.isNotEmpty()) SyncNote(notice, if (warning) syncRed else syncGreen)
        HorizontalDivider()
        Row {
            TextButton(enabled = !busy, onClick = { dialog = IntentSync.CLEAR }) {
                Text("移除本机副本", color = syncRed, fontSize = 12.sp)
            }
            if (session != null) TextButton(enabled = !busy, onClick = { dialog = IntentSync.ERASE }) {
                Text("删除两端数据", color = syncRed, fontSize = 12.sp)
            }
        }
    }
    dialog?.let { action ->
        AlertDialog(onDismissRequest = { dialog = null }, containerColor = Color.White,
            title = { Text(action.title, fontSize = 17.sp) },
            text = { Text(action.detail, fontSize = 13.sp, lineHeight = 20.sp) },
            confirmButton = { TextButton(onClick = { execute(action) }) {
                Text("确认" + action.title, color = if (action == IntentSync.UPLOAD) syncGreen else syncRed)
            } },
            dismissButton = { TextButton(onClick = { dialog = null }) { Text("取消") } })
    }
}
