package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.Login
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.*
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable
internal fun EntryButton(
    text:String, icon:ImageVector, modifier:Modifier=Modifier, enabled:Boolean=true,
    primary:Boolean=false, tinted:Boolean=false, action:()->Unit
) {
    val background=when { primary->Jade; tinted->Mint; else->Color.White }
    val foreground=when { primary->Color.White; tinted->Spice; else->Ink }
    val stroke=if(tinted) Color(0xFFEAC2B4) else MaterialTheme.colorScheme.outlineVariant
    Button(
        onClick=action, enabled=enabled, modifier=modifier.fillMaxWidth().heightIn(min=48.dp),
        shape=RoundedCornerShape(14.dp), border=if(primary)null else BorderStroke(1.dp,stroke),
        colors=ButtonDefaults.buttonColors(containerColor=background,contentColor=foreground),
        contentPadding=PaddingValues(horizontal=12.dp,vertical=8.dp)
    ){
        Icon(icon,null,Modifier.size(18.dp))
        Spacer(Modifier.width(8.dp))
        Text(text,textAlign=TextAlign.Center,fontWeight=FontWeight.Bold)
    }
}

@Composable
internal fun entryPhotos(rows:List<J>):List<J> {
    val grants=mutableListOf<J>()
    for(row in rows) {
        if(grants.size==3)break
        val media=row.optJSONObject("media") ?: continue
        val grant=row.authorizedPhoto(photoTime(media)) ?: continue
        if(grants.none { it.s("sha256")==grant.s("sha256") }) grants+=grant
    }
    return grants
}

@Composable
fun Welcome(
    login: () -> Unit, register: () -> Unit, guest: () -> Unit, signout:String="",
    preview:Snapshot?=null, onCampus:((String)->Unit)?=null
) {
    val rows=preview?.rank?.rows().orEmpty()
    val photos=entryPhotos(rows)
    BoxWithConstraints(Modifier.fillMaxSize().planBackground(),contentAlignment=Alignment.TopCenter){
        val scale=LocalDensity.current.fontScale
        val compact=maxHeight<700.dp || scale>1.3f
        // Leave room for all three identity actions before adding the decorative gallery.
        val galleryHeight=minOf(278.dp,maxWidth*.69f,maxHeight-(if(scale>1f) 516.dp else 430.dp))
        val showGallery=galleryHeight>=96.dp && scale<=1.5f
        val gap=if(compact) 6.dp else 10.dp
        Column(Modifier.widthIn(max=470.dp).fillMaxWidth().verticalScroll(remember{ScrollState(0)})
            .padding(horizontal=16.dp,vertical=if(compact) 6.dp else 12.dp),
            horizontalAlignment=Alignment.CenterHorizontally){
            BrandBar(preview?.scope?.campus.orEmpty(),preview?.cfg?.strings("campuses").orEmpty(),
                rows.any{it.isDemoDish()},onChange=onCampus)
            if(showGallery){
                Spacer(Modifier.height(if(compact)16.dp else 30.dp))
                val shape=RoundedCornerShape(20.dp)
                // Keep tap targets stable as the anonymous snapshot arrives, or a grant expires.
                if(photos.isEmpty()){
                    Box(Modifier.fillMaxWidth().height(galleryHeight),contentAlignment=Alignment.Center){
                        Image(painterResource(R.drawable.plan_noodle),null,Modifier.size(168.dp,126.dp))
                    }
                }else Row(Modifier.fillMaxWidth().height(galleryHeight).rotate(-4f),
                    horizontalArrangement=Arrangement.spacedBy(6.dp)){
                    CloudPhoto(photos.first(),Modifier.weight(1.2f).fillMaxHeight().clip(shape))
                    if(photos.size>1)Column(Modifier.weight(1f).fillMaxHeight(),
                        verticalArrangement=Arrangement.spacedBy(6.dp)){
                        for(i in 1 until photos.size)
                            CloudPhoto(photos[i],Modifier.weight(1f).fillMaxWidth().clip(shape))
                    }
                }
            }
            Spacer(Modifier.height(if(compact)20.dp else 40.dp))
            Text("今天，吃点喜欢的。",style=MaterialTheme.typography.headlineLarge.copy(
                fontSize=28.sp,lineHeight=36.sp,lineBreak=LineBreak.Heading),textAlign=TextAlign.Center)
            Spacer(Modifier.height(gap))
            Text("挑一顿合口味、合预算的校园餐。",color=Muted,
                style=MaterialTheme.typography.bodyMedium,textAlign=TextAlign.Center)
            Spacer(Modifier.height(if(compact)12.dp else 18.dp))
            EntryButton("登录",Icons.AutoMirrored.Outlined.Login,primary=true,action=login)
            Spacer(Modifier.height(gap))
            EntryButton("注册",Icons.Outlined.PersonAdd,action=register)
            Spacer(Modifier.height(gap))
            EntryButton("游客访问",Icons.Outlined.Explore,tinted=true,action=guest)
            Spacer(Modifier.height(gap))
            Text("游客可浏览菜单和公开评论。收藏、写评价时再登录。",color=Muted,
                style=MaterialTheme.typography.labelSmall,textAlign=TextAlign.Center)
            if(signout.isNotBlank())Text(signout,Modifier.semantics{liveRegion=LiveRegionMode.Polite},
                color=Muted,style=MaterialTheme.typography.bodySmall,textAlign=TextAlign.Center)
        }
    }
}

@Composable
private fun Credential(
    title: String, value: String, change: (String) -> Unit, password: Boolean, enabled: Boolean,
    requester: FocusRequester, invalid: Boolean, focusChanged: (Boolean) -> Unit = {}, next: () -> Unit
) {
    var visible by remember { mutableStateOf(false) }
    var focused by remember { mutableStateOf(false) }
    val stroke = when {
        invalid -> MaterialTheme.colorScheme.error
        focused -> Jade
        else -> DividerA
    }
    val shape = RoundedCornerShape(14.dp)
    Text(title, Modifier.clearAndSetSemantics { }, style = MaterialTheme.typography.labelMedium,
        color=Muted, fontWeight=FontWeight.Bold)
    Spacer(Modifier.height(6.dp))
    Row(
        Modifier.fillMaxWidth().border(if (focused) 2.dp else 1.dp, stroke, shape)
            .background(Color.White, shape).padding(start = 12.dp,end = if(password)0.dp else 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        BasicTextField(
            value = value, onValueChange = change, enabled = enabled, singleLine = true,
            modifier = Modifier.weight(1f).testTag(if (password) "password" else "account")
                .focusRequester(requester).onFocusChanged { focused = it.isFocused; focusChanged(it.isFocused) }
                .semantics { contentDescription = title }
                .heightIn(min = 48.dp),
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
        val submitView = remember { BringIntoViewRequester() }
        var passwordFocused by remember { mutableStateOf(false) }
        val leave:()->Unit={ focus.clearFocus(); secret=""; back() }
        BoxWithConstraints(Modifier.fillMaxSize().planBackground(),contentAlignment=Alignment.TopCenter){
            // The parent consumes IME insets. Keep both the password and the complete submit
            // action in reach even when the keyboard arrives after the field gains focus.
            LaunchedEffect(passwordFocused,maxHeight,alert) {
                if(passwordFocused){
                    withFrameNanos { }
                    submitView.bringIntoView()
                }
            }
            val compact=maxHeight<650.dp || LocalDensity.current.fontScale>1.3f
            val gap=if(compact)6.dp else 12.dp
            Column(Modifier.widthIn(max=470.dp).fillMaxWidth().verticalScroll(remember{ScrollState(0)})
                .padding(horizontal=16.dp,vertical=6.dp)){
                PlanBar(mode+"食间",leave)
                if(!compact){
                    Spacer(Modifier.height(6.dp))
                    BrandMark(64.dp)
                }
                Spacer(Modifier.height(gap))
                Text(if(purpose.isNotBlank())"登录后继续$purpose" else if(register)"创建你的账号" else "欢迎来到食间",
                    style=MaterialTheme.typography.titleMedium.copy(lineBreak=LineBreak.Heading))
                if(!compact || (purpose.isBlank() && !register)){
                    Spacer(Modifier.height(6.dp))
                    Text(if(register)"注册后可以设置口味和预算，随时都能调整。" else "管理你的口味和就餐记录",
                        style=MaterialTheme.typography.bodySmall.copy(lineBreak=LineBreak.Heading),color=Muted)
                }
                Spacer(Modifier.height(gap))
                PlanCard {
                    Credential("账号",account,{ account=it; localError=""; edited=true },
                        false,!blocked,userFocus,localError=="请输入账号"){passwordFocus.requestFocus()}
                    if(register)Text("3–24 位小写字母、数字或下划线",Modifier.padding(top=5.dp),
                        color=Muted,style=MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.height(gap))
                    Credential("密码",secret,{ secret=it; localError=""; edited=true },
                        true,!blocked,passwordFocus,localError=="请输入密码",{ passwordFocused=it },send)
                    if(register)Text("密码长度为 8–128 位",Modifier.padding(top=5.dp),
                        color=Muted,style=MaterialTheme.typography.bodySmall)
                    InlineProblem(alert)
                }
                Spacer(Modifier.height(gap))
                Box(Modifier.fillMaxWidth().bringIntoViewRequester(submitView).padding(bottom=8.dp)){
                    EntryButton(if(blocked)"正在$mode…" else mode,
                        if(register)Icons.Outlined.PersonAdd else Icons.AutoMirrored.Outlined.Login,
                        Modifier.testTag("auth-submit"),enabled=!blocked,primary=true,action=send)
                }
                EntryButton(if(register)"已有账号，去登录" else "没有账号，去注册",
                    if(register)Icons.AutoMirrored.Outlined.Login else Icons.Outlined.PersonAdd,enabled=!blocked){
                    focus.clearFocus()
                    secret=""
                    switchMode()
                }
                Spacer(Modifier.height(8.dp))
                EntryButton("返回",Icons.AutoMirrored.Outlined.ArrowBack,action=leave)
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
    val route=tabs[index]
    val icon = when (route) {
        Route.Home -> Icons.Outlined.RamenDining
        Route.Discover -> Icons.Outlined.Explore
        Route.Records -> Icons.Outlined.CalendarToday
        Route.Mine -> Icons.Outlined.PersonOutline
        else -> null
    }
    val color = if (selected) Jade else Muted
    Column(
        modifier.heightIn(min = 56.dp).clip(RoundedCornerShape(15.dp))
            .background(if(selected)Mint else Color.Transparent)
            .selectable(selected, onClick = open, role = Role.Tab)
            .padding(vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center
    ) {
        if(icon==null){
            Box(Modifier.size(29.dp).background(Brush.linearGradient(listOf(Color(0xFFFF865B),
                if(selected)Jade else Color(0xFFDA6444))),RoundedCornerShape(11.dp)),contentAlignment=Alignment.Center){
                AiSpark(Modifier.size(22.dp),Color.White)
            }
        }else{
            Icon(icon, null, Modifier.size(22.dp), tint = color)
            Spacer(Modifier.height(6.dp))
        }
        val label=MaterialTheme.typography.labelMedium
        val density=LocalDensity.current
        // Keep the two Chinese characters together when AI needs its own line.
        val width=if(icon==null && density.fontScale>=1.55f)
            Modifier.widthIn(max=with(density){label.fontSize.toDp()*2.15f}) else Modifier
        Text(route.title,width,color=color,textAlign=TextAlign.Center,style=label.copy(lineBreak=LineBreak.Heading),
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal)
    }
}

// Descendants see the remaining content width, which already excludes the rail.
internal val LocalNavigationRail = staticCompositionLocalOf { false }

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
                    repeat(tabs.size) { i ->
                        MealTab(i, selected == i, Modifier.fillMaxWidth()) { select(i) }
                    }
                }
                VerticalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Box(Modifier.weight(1f).fillMaxHeight().planBackground(), contentAlignment = Alignment.TopCenter) {
                    CompositionLocalProvider(LocalNavigationRail provides true) {
                        Box(Modifier.widthIn(max = 800.dp).fillMaxSize()) { content() }
                    }
                }
            }
        } else {
            Column(Modifier.fillMaxSize()) {
                Box(Modifier.weight(1f).fillMaxWidth().planBackground()) { content() }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Row(
                    Modifier.fillMaxWidth().testTag("bottom").selectableGroup()
                        .padding(horizontal = 8.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    repeat(tabs.size) { i ->
                        MealTab(i, selected == i, Modifier.weight(1f)) { select(i) }
                    }
                }
            }
        }
    }
}
