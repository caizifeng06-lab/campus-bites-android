package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.*
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

@Composable
private fun RiceBowl(modifier: Modifier) {
    Canvas(modifier) {
        val factor = minOf(size.width / 264f, size.height / 172f)
        withTransform({
            translate((size.width - 264f * factor) / 2, (size.height - 172f * factor) / 2)
            scale(factor, factor, Offset.Zero)
        }) {
            val wood = Color(0xFFA15D2C)
            val leaf = Color(0xFF4B9D6B)
            val pale = Color(0xFFAACFBC)
            drawOval(Color(0xFFD0E9DB), Offset(43f, 144f), Size(165f, 14f))
            for (x in listOf(84f, 124f)) {
                drawPath(Path().apply {
                    moveTo(x, 33f)
                    cubicTo(x-15, 23f, x+8, 19f, x, 8f)
                }, Color(0xFF74AA90), style = Stroke(4f, cap = StrokeCap.Round))
            }
            drawLine(wood, Offset(159f, 92f), Offset(223f, 15f), 7f, StrokeCap.Round)
            drawLine(wood, Offset(170f, 96f), Offset(246f, 35f), 7f, StrokeCap.Round)
            val rice = Path().apply {
                moveTo(40f, 86f)
                cubicTo(41f, 62f, 59f, 48f, 85f, 51f)
                cubicTo(104f, 32f, 139f, 28f, 157f, 47f)
                cubicTo(188f, 40f, 203f, 66f, 208f, 86f)
                close()
            }
            drawPath(rice, Color.White)
            drawPath(rice, pale, style = Stroke(2f))
            drawCircle(leaf, 21f, Offset(161f, 70f))
            drawCircle(Color(0xFF78B858), 21f, Offset(182f, 55f))
            drawCircle(Color(0xFF479666), 17f, Offset(194f, 73f))
            drawPath(Path().apply {
                moveTo(54f, 83f)
                cubicTo(55f, 51f, 89f, 42f, 113f, 53f)
                cubicTo(145f, 39f, 163f, 64f, 140f, 84f)
                close()
            }, Color(0xFFFFD16A))
            drawCircle(Color(0xFFEE802D), 14f, Offset(103f, 66f))
            drawCircle(Color(0xFFFFAF54), 4f, Offset(99f, 61f))
            drawPath(Path().apply {
                moveTo(27f, 82f)
                lineTo(223f, 82f)
                quadraticTo(208f, 127f, 153f, 140f)
                lineTo(150f, 148f)
                lineTo(100f, 148f)
                lineTo(97f, 140f)
                quadraticTo(43f, 127f, 27f, 82f)
                close()
            }, Jade)
            drawLine(Color(0xFFA7D9BE), Offset(44f, 96f), Offset(206f, 96f), 3f, StrokeCap.Round)
        }
    }
}

@Composable
fun Welcome(login: () -> Unit, register: () -> Unit, guest: () -> Unit,signout:String="") {
    BoxWithConstraints(Modifier.fillMaxSize().background(Color.White), contentAlignment = Alignment.TopCenter) {
        val height = maxHeight
        val compact = height < 570.dp || LocalDensity.current.fontScale >= 1.5f
        val art = when {
            compact && height < 530.dp -> 0.dp
            compact -> 78.dp
            height < 710.dp -> 132.dp
            else -> 198.dp
        }
        Column(
            Modifier.widthIn(max = 470.dp).fillMaxWidth().verticalScroll(remember { ScrollState(0) })
                .heightIn(min = height).padding(horizontal = 24.dp, vertical = if (compact) 8.dp else 24.dp),
            verticalArrangement = Arrangement.Center
        ) {
            if (art > 0.dp) {
                RiceBowl(Modifier.fillMaxWidth().height(art).background(Mint, RoundedCornerShape(24.dp))
                    .padding(vertical = if (compact) 6.dp else 18.dp))
                Spacer(Modifier.height(if (compact) 8.dp else 28.dp))
            }
            Text("食间", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineLarge)
            Spacer(Modifier.height(6.dp))
            Text("按口味和预算，选好这一餐。", color = Muted, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(if (compact) 14.dp else 34.dp))
            Primary("登录", Modifier.fillMaxWidth(), action = login)
            Spacer(Modifier.height(10.dp))
            Secondary("注册", Modifier.fillMaxWidth(), action = register)
            Spacer(Modifier.height(4.dp))
            TextButton(onClick = guest, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                Text("游客访问")
                Spacer(Modifier.width(8.dp))
                Icon(Icons.AutoMirrored.Outlined.ArrowForward, null, Modifier.size(17.dp))
            }
            Text(signout.ifEmpty{"可浏览和选餐，收藏与记录需要登录。"}, Modifier.fillMaxWidth(), color = Muted,
                style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
        }
    }
}

@Composable
private fun Credential(
    title: String, value: String, change: (String) -> Unit, password: Boolean, enabled: Boolean,
    requester: FocusRequester, invalid: Boolean, next: () -> Unit
) {
    var visible by remember { mutableStateOf(false) }
    var focused by remember { mutableStateOf(false) }
    val stroke = when {
        invalid -> MaterialTheme.colorScheme.error
        focused -> Jade
        else -> Color(0xFFC6D7CF)
    }
    val shape = RoundedCornerShape(14.dp)
    Text(title, Modifier.clearAndSetSemantics { }, style = MaterialTheme.typography.titleSmall)
    Spacer(Modifier.height(6.dp))
    Row(
        Modifier.fillMaxWidth().border(if (focused) 2.dp else 1.dp, stroke, shape)
            .background(Color(0xFFFAFCFB), shape).padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        BasicTextField(
            value = value, onValueChange = change, enabled = enabled, singleLine = true,
            modifier = Modifier.weight(1f).testTag(if (password) "password" else "account")
                .focusRequester(requester).onFocusChanged { focused = it.isFocused }
                .semantics { contentDescription = title }
                .heightIn(min = 54.dp),
            cursorBrush = SolidColor(Jade),
            textStyle = MaterialTheme.typography.bodyLarge.copy(color = Ink),
            visualTransformation = if (password && !visible) PasswordVisualTransformation() else VisualTransformation.None,
            keyboardOptions = KeyboardOptions(
                autoCorrectEnabled = false,
                keyboardType = if (password) KeyboardType.Password else KeyboardType.Ascii,
                imeAction = if (password) ImeAction.Done else ImeAction.Next
            ),
            keyboardActions = KeyboardActions(onDone = { next() }, onNext = { next() }),
            decorationBox = { input ->
                Box(Modifier.fillMaxWidth().padding(vertical = 12.dp), contentAlignment = Alignment.CenterStart) {
                    input()
                }
            }
        )
        if (password) {
            IconButton(onClick = { visible = !visible }, enabled = enabled, modifier = Modifier.size(48.dp)) {
                Icon(if (visible) Icons.Outlined.VisibilityOff else Icons.Outlined.Visibility,
                    if (visible) "隐藏密码" else "显示密码", Modifier.size(21.dp), tint = Muted)
            }
        }
    }
}

@Composable
private fun InlineProblem(message: String) {
    if (message.isNotBlank()) {
        Row(Modifier.fillMaxWidth().padding(top = 12.dp)
            .semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(Icons.Outlined.ErrorOutline, null, Modifier.size(19.dp), tint = MaterialTheme.colorScheme.error)
            Text(message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
fun AuthPage(
    register: Boolean, purpose: String, busy: Boolean, error: String, back: () -> Unit,
    switchMode: () -> Unit, submit: (String, String) -> Unit
) {
    val focus = LocalFocusManager.current
    var account by remember { mutableStateOf("") }
    val userFocus = remember { FocusRequester() }
    val passwordFocus = remember { FocusRequester() }
    key(register) {
        var secret by remember { mutableStateOf("") }
        var localError by remember { mutableStateOf("") }
        var sent by remember(busy, error) { mutableStateOf(false) }
        var edited by remember(error, busy) { mutableStateOf(false) }
        // A fast local rejection can return the same error before the first busy frame.
        LaunchedEffect(sent) {
            if (sent) {
                kotlinx.coroutines.delay(600)
                sent = false
            }
        }
        val blocked = busy || sent
        val alert = localError.ifEmpty { if (edited) "" else error }
        val send: () -> Unit = {
            if (!busy && !sent) {
                localError = when {
                    account.isBlank() -> "请输入账号"
                    secret.isBlank() -> "请输入密码"
                    else -> ""
                }
                when {
                    account.isBlank() -> userFocus.requestFocus()
                    secret.isBlank() -> passwordFocus.requestFocus()
                    else -> {
                        focus.clearFocus()
                        edited = false
                        sent = true
                        submit(account.trim(), secret)
                    }
                }
            }
        }
        val mode = if (register) "注册" else "登录"
        Box(Modifier.fillMaxSize().background(Color.White), contentAlignment = Alignment.TopCenter) {
            Column(
                Modifier.widthIn(max = 470.dp).fillMaxWidth().verticalScroll(remember { ScrollState(0) })
                    .padding(horizontal = 22.dp, vertical = 12.dp)
            ) {
                TextButton(onClick = { secret = ""; back() }, modifier = Modifier.heightIn(min = 48.dp),
                    contentPadding = PaddingValues(horizontal = 4.dp)) {
                    Icon(Icons.AutoMirrored.Outlined.ArrowBack, null, Modifier.size(19.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("返回")
                }
                Spacer(Modifier.height(20.dp))
                Text(mode + "食间", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineLarge)
                Spacer(Modifier.height(8.dp))
                Text(if (purpose.isBlank()) "管理你的口味和就餐记录" else "登录后继续$purpose",
                    color = Muted, style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(26.dp))
                Credential("账号", account, { account = it; localError = ""; edited = true },
                    false, !blocked, userFocus, localError == "请输入账号") { passwordFocus.requestFocus() }
                if (register) {
                    Text("3–24 位小写字母、数字或下划线", Modifier.padding(top = 5.dp),
                        color = Muted, style = MaterialTheme.typography.bodySmall)
                }
                Spacer(Modifier.height(16.dp))
                Credential("密码", secret, { secret = it; localError = ""; edited = true },
                    true, !blocked, passwordFocus, localError == "请输入密码", send)
                if (register) {
                    Text("密码长度为 8–128 位", Modifier.padding(top = 5.dp),
                        color = Muted, style = MaterialTheme.typography.bodySmall)
                }
                InlineProblem(alert)
                Spacer(Modifier.height(24.dp))
                Primary(if (blocked) "正在$mode…" else mode, Modifier.fillMaxWidth().testTag("auth-submit"),
                    enabled = !blocked, action = send)
                TextButton(onClick = { secret = ""; switchMode() }, enabled = !blocked,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                    Text(if (register) "已有账号，去登录" else "没有账号，去注册")
                }
            }
        }
    }
}

@Composable
fun UpgradePage(count: Int, error: String, cancel: () -> Unit, discard: () -> Unit) {
    var confirming by remember { mutableStateOf(false) }
    var started by remember(error) { mutableStateOf(false) }
    LaunchedEffect(started) {
        if (started && error.isNotBlank()) {
            kotlinx.coroutines.delay(600)
            started = false
        }
    }
    BackHandler(enabled = confirming && !started) { confirming = false }
    Box(Modifier.fillMaxSize().background(Color.White), contentAlignment = Alignment.Center) {
        Column(Modifier.widthIn(max = 470.dp).fillMaxWidth()
            .verticalScroll(remember { ScrollState(0) }).padding(24.dp)) {
            Icon(Icons.Outlined.WarningAmber, null, Modifier.size(30.dp), tint = MaterialTheme.colorScheme.error)
            Spacer(Modifier.height(16.dp))
            Text(if (confirming) "确认放弃旧资料？" else "升级前核对资料",
                Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
            Spacer(Modifier.height(12.dp))
            Text(if (confirming) "清理后无法找回未上传的内容。云端账号资料不会被删除。"
                 else "检测到 $count 项旧资料文件或缓存。请先核对云端是否已保留需要的内容。游客资料不会自动并入账号。",
                color = Muted, style = MaterialTheme.typography.bodyMedium)
            InlineProblem(error)
            Spacer(Modifier.height(24.dp))
            Primary(if (confirming) "确认清理" else "放弃旧资料", Modifier.fillMaxWidth(), !started) {
                if (confirming) {
                    if (!started) { started = true; discard() }
                } else confirming = true
            }
            Spacer(Modifier.height(10.dp))
            Secondary("取消", Modifier.fillMaxWidth(), !started) {
                if (confirming) confirming = false else cancel()
            }
        }
    }
}

@Composable
private fun MealTab(index: Int, selected: Boolean, modifier: Modifier, open: () -> Unit) {
    val (label, icon) = when (index) {
        0 -> "选餐" to Icons.Outlined.RamenDining
        1 -> "发现" to Icons.Outlined.Explore
        2 -> "记录" to Icons.Outlined.CalendarToday
        else -> "我的" to Icons.Outlined.PersonOutline
    }
    val color = if (selected) Jade else Muted
    Column(
        modifier.heightIn(min = 56.dp).clip(RoundedCornerShape(15.dp))
            .background(if (selected) Mint else Color.Transparent)
            .selectable(selected, onClick = open, role = Role.Tab)
            .padding(vertical = 6.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center
    ) {
        Icon(icon, null, Modifier.size(21.dp), tint = color)
        Spacer(Modifier.height(2.dp))
        Text(label, color = color, style = MaterialTheme.typography.labelMedium,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal)
    }
}

@Composable
fun Destinations(selected: Int, select: (Int) -> Unit, content: @Composable () -> Unit) {
    BoxWithConstraints(Modifier.fillMaxSize().background(Color.White)) {
        if (maxWidth >= 600.dp) {
            Row(Modifier.fillMaxSize()) {
                Column(
                    Modifier.width(96.dp).fillMaxHeight().testTag("rail").selectableGroup()
                        .verticalScroll(remember { ScrollState(0) }).padding(horizontal = 8.dp, vertical = 24.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    repeat(4) { i ->
                        MealTab(i, selected == i, Modifier.fillMaxWidth()) { select(i) }
                    }
                }
                VerticalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Box(Modifier.weight(1f).fillMaxHeight(), contentAlignment = Alignment.TopCenter) {
                    Box(Modifier.widthIn(max = 800.dp).fillMaxSize()) { content() }
                }
            }
        } else {
            Column(Modifier.fillMaxSize()) {
                Box(Modifier.weight(1f).fillMaxWidth()) { content() }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Row(
                    Modifier.fillMaxWidth().testTag("bottom").selectableGroup()
                        .padding(horizontal = 8.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    repeat(4) { i ->
                        MealTab(i, selected == i, Modifier.weight(1f)) { select(i) }
                    }
                }
            }
        }
    }
}
