package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.semantics.Role
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.*
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import java.time.*
import java.time.format.DateTimeFormatter
import java.util.UUID

@Composable fun Explore(s:AppState) {
    var campus by remember { mutableStateOf(s.filters.campus) }
    var kind by remember {mutableStateOf("校内")}
    var photosOnly by remember { mutableStateOf(false) }
    var query by remember {mutableStateOf("")}
    var place by remember {mutableStateOf("全部地点")}
    var category by remember {mutableStateOf("全部分类")}
    var sort by remember {mutableStateOf("综合")}
    var price by remember {mutableStateOf("价格")}
    var chooser by remember {mutableStateOf("")}
    val main = remember(s.menu,campus,kind) {s.menu.filter {it.kind==kind && (it.campus==campus || campus=="全部")}}
    val data=remember(main,query,place,category,sort,price,photosOnly) {
        val rows=main.filter {
            (!photosOnly || it.visual() is Visual.Reference) &&
            (place=="全部地点"||place==it.place) && (category=="全部分类"||category==it.category) &&
            (price=="价格" || (it.price?:Double.MAX_VALUE)<=price.substringBefore("元").toDouble()) &&
            (it.name+it.place+it.stall+it.category+it.tags.joinToString()).contains(query.trim(),true) &&
            (sort!="外卖线索" || it.delivery!="")
        }
        when(sort) {
            "价格升序"->rows.sortedBy {it.price?:Double.MAX_VALUE}
            "资料日期"->rows.sortedByDescending {it.date}
            else-> {
                val highlights=listOf("牛肉炒河粉","咖喱鸡盖浇饭","烧鸭套餐","葡挞","麻婆豆腐","白切鸡套餐","宫保鸡丁",
                    "棒棒鸡","杨枝甘露","煎饺","芒果豆花奶冻芋圆","锅包肉","担担面","鳗鱼饭","冰粉","双皮奶","钵钵鸡","胡椒猪肚鸡")
                rows.groupBy{it.place}.values.flatMap { it.withIndex() }.sortedWith(
                    compareBy<IndexedValue<Offer>> { if(it.value.stall.contains("教师"))2 else if(it.value.name in highlights)0 else 1 }
                        .thenBy{highlights.indexOf(it.value.name)}.thenBy{it.index}).map{it.value}
            }
        }
    }
    val scroll=rememberLazyGridState()
    LaunchedEffect(data){scroll.scrollToItem(0)}
    Column(Modifier.fillMaxSize().padding(horizontal=17.dp)) {
        Row(Modifier.fillMaxWidth().height(54.dp),verticalAlignment=Alignment.CenterVertically) {
            Label("发现",18,strong=true,modifier=Modifier.weight(1f))
            Chip(if(campus=="全部")"全部校区" else campus+"校区",arrow=true){chooser="校区"}
            Glyph(Icons.Outlined.Info,"资料说明"){s.modal="资料说明"}
        }
        SmallField(query,"搜索菜品、食堂、窗口或商家"){query=it}
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
            for((code,text) in listOf("校内" to "校内食堂","周边" to "周边商家")){
                if(code=="周边") Space(22)
                val sel=kind==code
                Column(Modifier.clickable {kind=code;place="全部地点";sort="综合";query="";category="全部分类";price="价格"}) {
                    Label(text,14,if(sel)Ink else Grey,sel,Modifier.padding(vertical=12.dp,horizontal=5.dp))
                    Box(Modifier.width(68.dp).height(2.dp).background(if(sel) Jade else White))
                }
            }
            Spacer(Modifier.weight(1f))
            Row(Modifier.clip(R8).toggleable(photosOnly,role=Role.Checkbox) { photosOnly=it }.padding(vertical=10.dp,horizontal=4.dp),
                verticalAlignment=Alignment.CenterVertically) {
                Icon(if(photosOnly) Icons.Outlined.CheckBox else Icons.Outlined.CheckBoxOutlineBlank,null,
                    Modifier.size(16.dp),tint=if(photosOnly) Jade else Grey)
                Space(4)
                Label("只看照片",12,if(photosOnly) Jade else Grey,photosOnly)
            }
        }
        HorizontalDivider(color=Line)
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(vertical=10.dp),horizontalArrangement=Arrangement.spacedBy(7.dp)){
            Chip(if(place=="全部地点")if(kind=="校内")"全部食堂" else "全部商户" else place.take(9),chosen=place!="全部地点",arrow=true){chooser="地点"}
            Chip(category,chosen=category!="全部分类",arrow=true){chooser="分类"}
            Chip(price,chosen=price!="价格",arrow=true){chooser="价格"}
            Chip(sort,chosen=sort!="综合",arrow=true){chooser="排序"}
        }
        val timestamp=remember(s.menuUpdated) {
            Instant.ofEpochMilli(s.menuUpdated).atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("MM-dd HH:mm"))
        }
        val serving=s.published?.takeIf { kind=="校内" && (campus==it.campus || campus=="全部") }
        val origin=when {
            serving!=null -> "${serving.campus}${serving.period} 第${serving.version}版"
            s.menuUpdated==0L -> "内置目录"
            s.refreshFailed || s.fromCache -> "缓存 $timestamp"
            else -> "云端 $timestamp"
        }
        val checked=data.count { it.valid(s.day.toString(),s.filters.period) }
        val supply=if(checked>0) "${checked} 道已核实" else "供应待核实"
        Row(verticalAlignment=Alignment.CenterVertically) {
            Label(if(s.loading)"读取本机目录…" else "${data.size} 条 · ${data.distinctBy{it.place}.size} 处 · $origin · $supply",11,Grey,modifier=Modifier.weight(1f))
            if(!s.loading) Label(when {
                s.refreshing || s.updatingServing -> "更新中…"
                s.refreshFailed -> "重试"
                else -> "刷新"
            },12,Jade,true,Modifier.clickable(enabled=!s.refreshing && !s.updatingServing){s.refreshMenu()}.padding(6.dp))
        }
        if(s.refreshFailed && !s.refreshing) Label("更新失败，继续使用离线目录。请检查网络后重试。",11,Orange)
        s.menu.firstOrNull{it.id==s.comparison}?.let { pinned ->
            Row(verticalAlignment=Alignment.CenterVertically){
                Label("对比中 · "+pinned.name+"　再选一道查看",12,Jade,modifier=Modifier.weight(1f),max=1)
                Label("取消",12,Grey,modifier=Modifier.clickable{s.comparison=""}.padding(8.dp))
            }
        }
        Space(8)
        if(data.isEmpty()&&!s.loading){
            Space(30);Label("没有匹配项，请尝试切换校区或清空条件。",13,Grey)
            Space(10);Chip("清空条件"){query="";place="全部地点";sort="综合";price="价格";category="全部分类";campus="全部";photosOnly=false}
        }
        LazyVerticalGrid(GridCells.Fixed(2),Modifier.weight(1f),state=scroll,
            horizontalArrangement=Arrangement.spacedBy(12.dp),verticalArrangement=Arrangement.spacedBy(17.dp),
            contentPadding=PaddingValues(bottom=24.dp)){
            items(data,key={it.id}){ o->
                Column(Modifier.clickable{s.detail(o)}) {
                    Box {
                        FoodImage(o,Modifier.fillMaxWidth().aspectRatio(1.52f))
                        Box(Modifier.align(Alignment.TopEnd).padding(5.dp).clip(R8).background(Ink.copy(alpha=.33f))
                            .clickable{s.star(o)}.padding(7.dp)){
                            Icon(if(o.id in s.me.favorites) Icons.Outlined.Bookmark else Icons.Outlined.BookmarkBorder,
                                "收藏"+o.name,Modifier.size(17.dp),tint=White)
                        }
                    }
                    Space(6)
                    Row(verticalAlignment=Alignment.CenterVertically){
                        Label(o.name,13,strong=true,modifier=Modifier.weight(1f),max=1)
                        Space(3);Label(money(o.price)+(if(o.spec in listOf("串","份","煲","个","只"))"/"+o.spec else ""),12,if(o.price==null)Grey else Orange,true)
                    }
                    Label(o.location,11,Grey,max=1)
                    if(o.revision>0) Label(if(o.valid(s.day.toString(),s.filters.period)) "本餐已核实" else "本餐待核实",11,Jade)
                }
            }
        }
    }
    if(chooser!="") {
        val choices=when(chooser){
            "校区" ->listOf("全部","粤海","丽湖")
            "地点" ->listOf("全部地点")+main.map{it.place}.distinct()
            "分类" ->listOf("全部分类")+main.map{it.category}.distinct()
            "价格" ->listOf("价格","10元内","15元内","20元内","30元内","50元内")
            else ->listOfNotNull("综合","价格升序","资料日期",if(kind=="周边") "外卖线索" else null)
        }
        AlertDialog(onDismissRequest={chooser=""},title={Label(chooser,16,strong=true)},containerColor=White,
            text={Column(Modifier.verticalScroll(rememberScrollState())){
                choices.forEach {item-> Label(item,13,if(item in listOf(campus,place,price,category,sort))Jade else Ink,
                    modifier=Modifier.fillMaxWidth().clickable {
                        when(chooser){
                            "校区"->{campus=item;place="全部地点";category="全部分类"}
                            "地点"->place=item
                            "分类"->category=item
                            "价格"->price=item
                            else->sort=item
                        };chooser=""
                    }.padding(vertical=11.dp)) }
            }},confirmButton={TextButton(onClick={chooser=""}){Text("取消")}})
    }
}

@Composable fun DirectoryPanel(s:AppState) {
    val o=s.menu.find {it.id==s.active?.id}
    val pinned=s.menu.find {it.id==s.comparison}
    when(s.modal) {
        "菜品对比" -> if(o!=null && pinned!=null) {
            Row(horizontalArrangement=Arrangement.spacedBy(12.dp)){
                for(row in listOf(pinned,o)) Column(Modifier.weight(1f)){
                    FoodImage(row,Modifier.fillMaxWidth().aspectRatio(1.48f))
                    Space(8);Label(row.name,14,strong=true)
                    Label(money(row.price),14,Orange,true)
                    Label(row.spec.ifBlank{"规格未知"},12,Grey)
                    Space(8);Label(row.campus+" · "+row.location,12)
                    Label(if(row.valid(s.day.toString(),s.filters.period)) "本餐已核实" else "本餐待核实",12,Jade)
                    Label("资料日期 "+row.date.ifBlank{"未知"},11,Grey)
                    if(row.checked!="") Label(row.verification(),11,Grey)
                    Space();Action("查看详情",Modifier.fillMaxWidth(),false){s.detail(row)}
                }
            }
            Space()
            Label("仅供参考。请核对规格、核实日期和实际售价，周边餐品未计配送费。",12,Grey)
            Space();Action("结束对比",Modifier.fillMaxWidth()){s.comparison="";s.modal=""}
        }
        "资料说明" -> {
            val uri=LocalUriHandler.current
            Label("内置资料包　2026-12-21",14,strong=true)
            Space()
            Label("校内和周边信息来自公开资料。发布日期与现场核实时间分别记录。历史价格仅供参考，供应、营业及是否可送达以当日核实为准。示例菜单用于体验流程。同款参考来自 Wikimedia Commons，点开菜品可查看作者及许可。AI 示意和同款参考均非门店实拍。“只看照片”会隐藏示意图和无图记录。点击刷新只下载公开菜单，搜索和筛选在本机进行。")
            Space()
            Label("南区二楼部分数据由 ljunnan24-hash 整理，按 CC BY 4.0 许可改编，已调整分类并精简字段。",12,Grey)
            Space()
            Action("查看数据许可",primary=false){runCatching{uri.openUri("https://creativecommons.org/licenses/by/4.0/")}}
        }
        "详情" -> if(o!=null) {
            val uri=LocalUriHandler.current
            val context=LocalContext.current
            fun copy(text:String) {
                val clip=context.getSystemService(android.content.ClipboardManager::class.java)
                clip?.setPrimaryClip(android.content.ClipData.newPlainText("食间",text))
            }
            FoodImage(o,Modifier.fillMaxWidth().aspectRatio(2.25f));Space()
            Row { Label(o.name,16,strong=true,modifier=Modifier.weight(1f));Label(money(o.price),15,Orange,true) }
            Space(5);Label(o.campus+" · "+o.location,13)
            Label(o.category+" · "+o.spec.ifBlank{"规格未注明"},12,Grey)
            (o.visual() as? Visual.Reference)?.credit?.let { photo ->
                fun open(link:String) {
                    runCatching { uri.openUri(link) }.onFailure { copy(link);s.modal="";s.banner="图片来源地址已复制" }
                }
                Label("同款参考 · 非本店实拍",11,Grey)
                Row(verticalAlignment=Alignment.CenterVertically) {
                    Label("摄影　"+photo.author+" ↗",11,Jade,modifier=Modifier.weight(1f)
                        .clickable { open(photo.source) }.padding(vertical=7.dp))
                    Label(photo.license+" ↗",11,Jade,modifier=Modifier.clickable { open(photo.terms) }.padding(7.dp))
                }
            }
            Space()
            Label(if(o.demo)"教学样例，非真实在售菜单" else if(o.valid(s.day.toString(),s.filters.period))"本餐已核实" else "本餐待核实 · 不作为当前在售推荐",13,Jade,true)
            Label("资料来源　"+o.source+"　"+o.date.ifBlank{"日期不详"},12,Grey)
            if(!o.demo) {
                Label("核实记录　"+if(o.checked.isBlank())"未现场核实，历史价格仅供参考" else o.verification()+" · 仅当餐有效",12,Grey)
                if(o.kind=="周边")Label("外卖线索　"+o.delivery.ifBlank{"暂无可核实信息"}+"。当前配送请自行确认。",12,Grey)
                if(o.stall.contains("教师"))Label("教师窗口，学生购买资格待核实。",12,Orange)
                if(o.source.contains("ljunnan24-hash"))Label("CC BY 4.0 · 已整理字段和分类",11,Grey)
                if(o.url.startsWith("https://") || o.url.startsWith("http://")) Label(if(o.source=="大众点评 · 门店相册") "查看门店相册 ↗" else "查看公开来源 ↗",13,Jade,true,Modifier.clickable {
                    runCatching{uri.openUri(o.url)}.onFailure {copy(o.url);s.modal="";s.banner="来源地址已复制"}
                }.padding(vertical=9.dp))
            }
            Label("配料与过敏风险请向窗口核实。",12,Grey)
            Space()
            Row(horizontalArrangement=Arrangement.spacedBy(9.dp)) {
                Action(if(o.id in s.me.favorites)"取消收藏" else "收藏",Modifier.weight(1f),false){s.star(o)}
                Action(if(o.id in s.me.blocked)"取消避雷" else "避雷",Modifier.weight(1f),false){
                    s.update(s.me.copy(blocked=o.id.toggledIn(s.me.blocked)),"已更新避雷")
                }
                Action("记一餐",Modifier.weight(1f)){s.record(o)}
            }
            Space()
            Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                if(!o.demo)Chip(when(pinned?.id){null->"加入对比";o.id->"取消对比";else->"查看对比"},chosen=pinned!=null){
                    when(pinned?.id) {
                        null->{s.comparison=o.id;s.modal="";s.tab=1}
                        o.id->s.comparison=""
                        else->s.modal="菜品对比"
                    }
                }
                Chip("复制菜名"){copy(o.name);s.modal="";s.banner="已复制菜名，可自行搜索"}
                if(!o.demo)Chip("提交纠错"){s.modal="提交纠错"}
                if(s.ranking.results.any{it.item.id==o.id}) Chip("选这道"){
                    s.feature(o.id,true);s.tab=0;s.modal=""
                }
            }
        }
        "提交纠错","新增菜品" -> Propose(s,if(s.modal=="新增菜品")null else o)
        "维护小组" -> Review(s)
    }
}

@Composable private fun Propose(s:AppState,old:Offer?) {
    val remote=s.cloudMode && (old==null || old.kind=="校内")
    if(s.cloudMode && !remote) {
        Label("校园维护只受理校内菜品。请先切换到本机维护，再提交周边资料纠错。",12,Grey)
        Space()
        Action("切换至本机维护"){s.useLocalServing();s.modal=""}
        return
    }
    val actions=rememberReviewActions(s)
    val snapshot=s.published
    if(old==null && s.modal=="提交纠错") {
        Label("目录更新后找不到这条记录，请返回列表重新核对。",12,Orange)
        return
    }
    if(remote && (snapshot==null || old!=null && old.campus!=snapshot.campus)) {
        Label("请先在选餐页读取对应校区的云端当餐菜单，再提交纠错。",13,Grey)
        Space()
        Action("选择校区"){ s.tab=0;s.modal="选择校区与食堂" }
        return
    }
    if(remote && s.currentUser==null) {
        Label("提交到校园维护组需登录。游客仍可切换至本机维护。",13,Grey)
        Space()
        Action("去登录"){s.modal="账号与同步"}
        return
    }
    var name by remember{mutableStateOf(old?.name.orEmpty())}
    var place by remember{mutableStateOf(old?.place.orEmpty())}
    var stall by remember{mutableStateOf(old?.stall.orEmpty())}
    var price by remember{mutableStateOf(old?.price?.toString().orEmpty())}
    var proof by remember{mutableStateOf("")}
    var tags by remember{mutableStateOf(old?.tags.orEmpty())}
    var knownFree by remember{mutableStateOf(emptySet<String>())}
    var op by remember{mutableStateOf(if(old==null)"新增" else "核实供应")}
    var period by remember{mutableStateOf(s.filters.period)}
    var campus by remember{mutableStateOf(old?.campus?:s.filters.campus)}
    val topic=if(remote)"校园维护组 · 云端第 "+snapshot?.version+" 版" else "本机维护组 · 仅此设备"
    Label(topic+"。审核后才会改动目录，请勿填写个人信息。",12,Grey)
    Space()
    if(old==null){
        if(remote)Label(campus+"校区",12,Grey) else Options(listOf("粤海","丽湖"),setOf(campus)){campus=it}
        Space();SmallField(place,"食堂或餐厅名称"){place=it.take(50)}
        Space();SmallField(stall,"窗口"){stall=it.take(50)}
        Space();SmallField(name,"菜品名称"){name=it.take(60)}
    }else {
        Label(old.location+" · "+old.name,14,strong=true)
        val actions=if(!old.specificWindow) listOf("核实供应","价格变更","暂停供应","重新供应")
            else if(old.status in listOf("窗口关闭","窗口暂停")) windowActions
            else listOf("核实供应","价格变更","暂停供应","重新供应")+windowActions
        Space();Options(actions,setOf(op)){op=it}
        if(op in windowActions) Label("本次更新影响同一窗口的所有菜。复业后需逐道确认供应。",12,Orange)
    }
    Section("核实餐次 · ${s.day}")
    if(remote) Label(period+" · 按当前餐次提交",12,Grey) else Options(periods,setOf(period)){period=it}
    val active=op!="暂停供应" && op !in windowActions
    Space();if(active)SmallField(price,"现场核实的价格（元）"){price=it.take(7)}
    if(active) {
        Section("口味标签")
        Options(flavors,tags){tags=it.toggledIn(tags)}
        Section("窗口明确确认不含的食材")
        Label("未确认请留空，默认配料未知。不得凭菜名推断。",12,Grey)
        Space(8);Options(allergens,knownFree){knownFree=it.toggledIn(knownFree)}
    }
    Space();SmallField(proof,"填写证据来源，如现场价牌、窗口及时间"){proof=it.take(120)}
    Space()
    val value=price.toDoubleOrNull()
    val newId=remember { UUID.randomUUID().toString() }
    val requestId=remember(old,name,place,stall,op,proof,tags,knownFree,price,period,campus,s.day){UUID.randomUUID().toString()}
    val started=remember(requestId){System.currentTimeMillis()}
    if(actions.notice.isNotBlank())Label(actions.notice,12,Orange)
    Action(if(actions.busy)"正在提交…" else "提交审核",Modifier.fillMaxWidth(),enabled=!actions.busy && name.isNotBlank()&&place.isNotBlank()&&proof.isNotBlank()&&
        (old?.status !in setOf("窗口暂停","窗口关闭") || op in windowActions)&&
        (!active || (value!=null && value in 0.0..999.99 && Regex("[0-9]+(\\.[0-9]{1,2})?").matches(price)))) {
        val item=(old?:Offer(name.trim(),place.trim(),stall.trim(),campus=campus,id=newId,
            source=if(remote)"校园维护组" else "本机维护组",date=s.day.toString())).copy(price=if(active)value else old?.price,
            period=period,checked=s.day.toString(),status=if(active)"供应" else op, tags=tags, knownFree=knownFree)
        val c=Change(item,op,proof.trim(),s.currentUser?:"游客",at=started,id=requestId)
        if(remote) actions.run { auth ->
            val result=CampusReview.propose(auth,c)
            if(auth===SyncClient.session) {
                s.modal=""
                s.banner="云端申请 · "+result.result
            }
        } else {
            s.publish(s.directory.copy(changes=listOf(c)+s.directory.changes))
            s.modal="";s.banner="已提交，等待维护组审核"
        }
    }
}
@Composable private fun Review(s:AppState) {
    val actions=rememberReviewActions(s)
    var cloudRows by remember(s.currentUser){ mutableStateOf<List<Change>?>(null) }
    val remote=s.cloudMode
    val user=s.currentUser
    val snapshot=s.published
    fun reload()=actions.run { auth ->
        val rows=CampusReview.list(auth)
        if(SyncClient.session===auth) cloudRows=rows
    }
    Row(horizontalArrangement=Arrangement.spacedBy(10.dp)) {
        Chip("本机维护",chosen=!remote){s.useLocalServing()}
        Chip("校园维护",chosen=remote){s.refreshServing()}
    }
    Space()
    if(remote) {
        Label(s.filters.campus+"校区 · "+s.filters.period+" · 切换数据来源也会更新选餐页",12,Grey)
        if(snapshot==null) {
            Label(if(s.updatingServing)"读取云端当餐菜单…" else "云端当餐服务尚未发布或网络不可用。请重试或使用本机维护。",12,Orange)
            return
        }
        if(user==null) {
            Label("登录后可提交、查看自己的申请。维护者只能审核获授权校区。",12,Grey)
            Space()
            Action("去登录"){s.modal="账号与同步"}
            return
        }
        LaunchedEffect(user,snapshot.version){ reload() }
        Label("第 "+snapshot.version+" 版 · 最近 200 条可见申请，采纳后刷新对应校区。",12,Grey)
        if(actions.notice.isNotBlank()) Label(actions.notice,12,Orange)
        Space()
        Action(if(actions.busy)"正在处理…" else "刷新申请",Modifier.fillMaxWidth(),false,!actions.busy){reload()}
        Space()
    }
    val d=if(remote) Directory(changes=cloudRows.orEmpty()) else s.directory
    val allowed=s.isMaintainer && user!=null && (remote || user in d.members)
    if(!remote){
        if(s.hasLegacyDirectory) Label("旧版本机目录未标记服务环境，已单独保留。请重新确认当餐信息。",12,Grey)
        Label("本机共用目录 · ${d.members.size} 位维护者\n可在开发服务创建维护账号。普通学生可报错，审核权仅向维护者开放。",12,Grey)
        Space()
        if(s.isMaintainer && user!=null && !allowed) {
            Action("加入本机维护组") {s.publish(d.copy(members=d.members+user))}
            Space()
        }
    }
    Action("新增食堂或菜品",Modifier.fillMaxWidth(),false){s.modal="新增菜品"}
    if(d.changes.isEmpty() && (!remote || cloudRows!=null)){Space();Label("暂无变更申请",13,Grey)}
    for(c in d.changes)key(c.id) {
        Space();HorizontalDivider(color=Line);Space()
        Label(c.item.name+" · "+c.operation+" · "+c.result,14,strong=true)
        Label(c.item.location+" · "+c.item.checked+c.item.period,12,Grey)
        Label("原价格 "+money((c.old?:s.menu.find{it.id==c.item.id})?.price)+" → "+money(c.item.price),12,Grey)
        Label("来源　"+c.proof+" · "+c.author,12)
        Label("确认不含　"+c.item.knownFree.joinToString("、").ifBlank{"未知"}+"　口味 "+c.item.tags.joinToString("、").ifBlank{"未知"},12,Grey)
        if(c.result!="待审核") {
            val time=Instant.ofEpochMilli(c.reviewed).atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("MM-dd HH:mm"))
            Label("${c.reviewer}　$time　${c.explanation}",12,Jade)
            if(c.result=="版本冲突")Label("目录已有新版本，请从详情页重新核对后提交。",12,Orange)
        } else if(allowed) {
            var why by remember{mutableStateOf("")};Space()
            SmallField(why,"审核依据与理由"){why=it.take(100)};Space()
            Row(horizontalArrangement=Arrangement.spacedBy(12.dp)){
                for(ok in listOf(false,true)) Action(if(ok)"采纳" else "驳回",Modifier.weight(1f),ok,why.isNotBlank() && !actions.busy){
                    if(remote) actions.run { auth ->
                        val reviewed=CampusReview.review(auth,c,ok,why)
                        if(auth===SyncClient.session) {
                            cloudRows=d.changes.map { if(it.id==c.id) reviewed else it }
                            if(reviewed.result=="已采纳") s.refreshServing()
                            s.banner="云端审核 · "+reviewed.result
                        }
                    } else s.publish(d.review(c.id,ok,user!!,why,s.base))
                }
            }
        }
    }
}
