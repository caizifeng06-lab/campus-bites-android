@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import java.math.BigDecimal
import java.time.LocalDate

private val corners = RoundedCornerShape(16.dp)
private val gap = Arrangement.spacedBy(10.dp)
private val facets = linkedMapOf("category" to "按类别", "name" to "按菜名", "day" to "按日期",
    "source" to "按来源", "note" to "按原因", "period" to "按餐次")
private val ranges = linkedMapOf("all" to "全部日期", "last7" to "近 7 天",
    "last30" to "近 30 天", "unknown" to "日期不明")

@Composable
private fun Heading(label: String) {
    Text(label, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
}

@Composable
private fun Caption(label: String) {
    Text(label, color = Muted, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun Option(label: String, chosen: Boolean, enabled: Boolean = true, onClick: () -> Unit) {
    Box(
        Modifier.defaultMinSize(minWidth = 48.dp, minHeight = 48.dp)
            .clip(RoundedCornerShape(13.dp))
            .background(if (chosen) Jade else MaterialTheme.colorScheme.surfaceVariant)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics { selected = chosen }
            .padding(horizontal = 12.dp, vertical = 9.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(label, style = MaterialTheme.typography.titleSmall,
            color = if (chosen) MaterialTheme.colorScheme.onPrimary else Ink,
            textAlign = TextAlign.Center)
    }
}

@Composable
private fun Options(values: List<String>, current: String, enabled: Boolean, select: (String) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        values.forEach { name -> Option(name, current == name, enabled) { select(name) } }
    }
}

private fun J.feedbackText(): String =
    listOf(s("rating"), s("note"), s("action"), s("comment")).filter { it.isNotBlank() }.joinToString(" · ")

@Composable
private fun Receipt(row: J, detail: Boolean = false) {
    val place = row.s("location").ifEmpty { row.location() }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (row.has("day")) {
            Caption(listOf(row.s("day").ifEmpty { "日期不明" }, row.s("period"), row.s("source")).joinToString(" · "))
        }
        Text(row.s("name"), style = MaterialTheme.typography.titleMedium)
        val line = listOf(place, row.s("spec"), if (row.isNull("priceCents")) "" else row.money())
            .filter { it.isNotEmpty() }.joinToString(" · ")
        if (line.isNotEmpty()) Caption(line)
        if (detail && row.s("category").isNotEmpty()) Caption("分类 · "+row.s("category"))
        if (row.feedbackText().isNotEmpty()) {
            Text(row.feedbackText(), color = Jade, style = MaterialTheme.typography.bodySmall)
        }
    }
}

internal fun J.receiptOfferId(): String = when (s("source")) {
    "推荐", "公开目录" -> s("offer")
    else -> ""
}

@Composable
private fun IllustratedReceipt(row: J, modifier: Modifier, detail: Boolean = false) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        RecallThumbnail(row, row.receiptOfferId(), if (detail) 96.dp else 76.dp)
        Receipt(row, detail)
    }
}

@Composable
private fun Receipts(rows: List<J>, open: (String) -> Unit) {
    if (rows.isEmpty()) {
        Text("还没有符合条件的就餐记录。",Modifier.fillMaxWidth().background(Mint, corners).padding(16.dp))
    }
    for (row in rows) {
        IllustratedReceipt(row, Modifier.fillMaxWidth().heightIn(min = 56.dp).clip(corners)
            .clickable(role = Role.Button, onClickLabel = "查看记录") { open(row.id()) }
            .padding(horizontal = 4.dp, vertical = 8.dp))
        HorizontalDivider()
    }
}

internal data class RecentMeals(val count:Int,val distinct:Int,val unpriced:Int,val fen:Long){
    val amount get()=if(count==unpriced)"—" else "¥"+BigDecimal.valueOf(fen,2).toPlainString()
}

internal fun recentMeals(meals:List<J>,today:LocalDate):RecentMeals{
    val days=(0L..6L).map{today.minusDays(it).toString()}.toSet()
    val week=meals.filter{it.s("day") in days}
    // A manual entry cannot be assumed to refer to a catalog offer with the same name.
    val distinct=week.distinctBy{row->
        val offer=row.receiptOfferId()
        if(validId(offer))listOf(offer) else listOf(row.s("name"),row.s("location"),row.s("spec"))
    }
    return RecentMeals(week.size,distinct.size,week.count{it.isNull("priceCents")},week.sumOf{it.optLong("priceCents")})
}

@Composable
internal fun JournalAction(label:String,icon:ImageVector,enabled:Boolean=true,accent:Boolean=false,action:()->Unit){
    val shape=RoundedCornerShape(18.dp)
    val tint=if(!enabled)Muted else if(accent)Jade else Ink
    Box(Modifier.sizeIn(minWidth=48.dp,minHeight=48.dp).clip(shape)
        .clickable(enabled=enabled,role=Role.Button,onClick=action),contentAlignment=Alignment.Center){
        Row(Modifier.background(if(accent)Mint else Color.White,shape)
            .border(1.dp,if(accent)Color(0xFFF5BFA9) else MaterialTheme.colorScheme.outlineVariant,shape)
            .padding(horizontal=10.dp,vertical=7.dp),verticalAlignment=Alignment.CenterVertically,
            horizontalArrangement=Arrangement.spacedBy(4.dp)){
            Icon(icon,null,Modifier.size(16.dp),tint=tint)
            Text(label,style=MaterialTheme.typography.bodySmall,color=tint,fontWeight=FontWeight.SemiBold)
        }
    }
}

@Composable
private fun TimelineMeal(b:Bites,row:J,today:LocalDate,open:(String)->Unit){
    val offer=row.receiptOfferId()
    val whenEaten=when(row.s("day")){
        today.toString()->"今天"
        today.minusDays(1).toString()->"昨天"
        else->""
    }
    val date=listOf(row.s("day").ifEmpty{"日期不明"},row.s("period"),row.s("source"))
        .filter{it.isNotBlank()}.joinToString(" · ")
    FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
        if(whenEaten.isNotBlank())Text(whenEaten,color=Spice,style=MaterialTheme.typography.labelLarge)
        Text(date,Modifier.semantics{heading()},color=Muted,style=MaterialTheme.typography.labelLarge)
    }
    PlanCard(Modifier.fillMaxWidth(),padding=11.dp){
        BoxWithConstraints {
            val stacked=maxWidth<306.dp || LocalDensity.current.fontScale>1.3f
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(10.dp)){
                if(!stacked && validId(offer))RecallThumbnail(row,offer,92.dp)
                Column(Modifier.weight(1f)){
                    Column(Modifier.fillMaxWidth().heightIn(min=48.dp)
                        .clickable(role=Role.Button,onClickLabel="查看记录"){open(row.id())},
                        verticalArrangement=Arrangement.spacedBy(4.dp)){
                        if(stacked && validId(offer))RecallThumbnail(row,offer,92.dp)
                        FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                            Text(row.s("name"),fontSize=16.sp,lineHeight=22.sp,fontWeight=FontWeight.Bold)
                            Text(if(row.isNull("priceCents"))"未填金额" else "¥"+yuan(row.i("priceCents")),
                                color=if(row.isNull("priceCents"))Muted else Jade,style=MaterialTheme.typography.titleSmall)
                        }
                        val info=listOf(row.s("location").ifEmpty{row.location()},row.s("spec"))
                            .filter{it.isNotBlank()}.joinToString(" · ")
                        val score=if(validId(offer))b.menu.firstOrNull{it.id()==offer}?.optJSONObject("ratingSummary")
                            ?.publishedAverage() else null
                        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                            if(info.isNotEmpty())Caption(info)
                            if(score!=null)Box(Modifier.align(Alignment.CenterVertically).semantics{
                                contentDescription="当前菜品评分 $score 分"
                            }){StarRow(score,14.dp)}
                        }
                        if(row.feedbackText().isNotEmpty())Text(row.feedbackText(),color=Jade,style=MaterialTheme.typography.bodySmall)
                    }
                    FlowRow(horizontalArrangement=Arrangement.spacedBy(5.dp)){
                        JournalAction("我的反馈",Icons.Outlined.SentimentSatisfied,!b.busy,true){open(row.id())}
                        if(validId(offer)){
                            JournalAction("菜评",Icons.Outlined.StarBorder,!b.busy){
                                b.open(Target(Route.OfferReviews,obj("meal" to row.id()),offer))
                            }
                            JournalAction("再选",Icons.Outlined.Replay,!b.busy){b.open(Target(Route.Detail,id=offer))}
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Timeline(b: Bites, date: String, select: (String)->Unit, open: (String) -> Unit) {
    val rows = b.me.rows("meals").sortedWith(compareByDescending<J>{it.s("day")}.thenByDescending{it.optLong("at")})
    val today = LocalDate.parse(b.f.day)
    val recent=recentMeals(rows,today)
    var choosing by remember(date){mutableStateOf(date.isNotEmpty())}
    BrandBar(b)
    @Composable fun title(label:String){
        Text(label,Modifier.semantics{heading()},fontSize=18.sp,lineHeight=25.sp,fontWeight=FontWeight.Bold)
    }
    FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalArrangement=Arrangement.Center){
        Box(Modifier.align(Alignment.CenterVertically)){title("用餐记录")}
        ScanOrders(b,label="导入订单"){b.open(Target(Route.Report,id="manualOrder"))}
    }
    PlanCard(Modifier.fillMaxWidth(),padding=12.dp){
        FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
            Row(Modifier.heightIn(min=48.dp).clip(corners)
                .clickable(role=Role.Button,onClickLabel=if(choosing)"收起日期" else "按日期筛选"){choosing=!choosing},
                verticalAlignment=Alignment.CenterVertically){
                Text("近 7 天 · "+recent.count+" 餐",style=MaterialTheme.typography.bodyMedium)
                Icon(if(choosing)Icons.Outlined.ExpandLess else Icons.Outlined.ExpandMore,null,Modifier.size(18.dp))
            }
            JournalAction("每日菜单",Icons.Outlined.DateRange,!b.busy,true){b.go(Route.Plans)}
        }
        FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceEvenly,verticalArrangement=gap){
            listOf(recent.count.toString() to "确认吃过",recent.amount to if(recent.unpriced>0)"已填金额" else "用餐金额",
                recent.distinct.toString() to "不同菜品").forEach{(value,label)->
                Column(horizontalAlignment=Alignment.CenterHorizontally,modifier=Modifier.padding(horizontal=4.dp)){
                    Text(value,fontSize=24.sp,lineHeight=32.sp,fontWeight=FontWeight.Bold)
                    Caption(label)
                }
            }
        }
        if(recent.unpriced>0)Caption(recent.unpriced.toString()+" 餐未填金额")
    }
    if(choosing){
        val days = (0..6).map { today.minusDays(it.toLong()) }
        val counts = rows.groupingBy { it.s("day") }.eachCount()
        Column(Modifier.fillMaxWidth().background(Mint,corners).padding(horizontal=4.dp,vertical=8.dp), verticalArrangement = gap) {
            Row(Modifier.fillMaxWidth().horizontalScroll(remember { ScrollState(0) }),horizontalArrangement = Arrangement.SpaceBetween) {
                days.forEach { day ->
                    val key = day.toString()
                    val active = date == key
                    val count = counts[key] ?: 0
                    val label = if (day == today) "今天" else "周" + "一二三四五六日"[day.dayOfWeek.value-1]
                    val color = if (active) MaterialTheme.colorScheme.onPrimary else Ink
                    Column(Modifier.widthIn(min = 48.dp).clip(RoundedCornerShape(12.dp))
                        .background(if (active) Jade else Mint)
                        .clickable { select(if (active) "" else key) }
                        .semantics(mergeDescendants = true) { selected = active; contentDescription = "$key，$count 餐" }
                        .padding(6.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(label, style = MaterialTheme.typography.labelSmall, color = color)
                        Text(day.dayOfMonth.toString(), style = MaterialTheme.typography.titleMedium, color = color)
                        Text(if (count==0) "–" else "$count 餐", style = MaterialTheme.typography.labelSmall, color = color)
                    }
                }
            }
        }
    }
    if(date.isNotEmpty())Secondary("查看全部日期"){select("")}
    FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalArrangement=Arrangement.Center){
        Box(Modifier.align(Alignment.CenterVertically)){title("最近吃过")}
        JournalAction("手填记餐",Icons.Outlined.Add,!b.busy){b.go(Route.Manual)}
        JournalAction("口味报表",Icons.Outlined.BarChart,!b.busy){b.go(Route.Report)}
    }
    val selected=rows.filter{date.isEmpty() || it.s("day")==date}
    if(selected.isEmpty())PlanCard{Text("还没有符合条件的就餐记录。")}
    selected.forEach{row->key(row.id()){TimelineMeal(b,row,today,open)}}
    FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
        if(b.undoId.isNotBlank())Secondary("撤销修改",enabled=!b.busy && b.uncertain==null){b.undo()}
        Secondary("刷新",enabled=!b.busy){b.refresh()}
    }
}

private class ReportFilter {
    var range by mutableStateOf("all")
    var liked by mutableStateOf(false)
    var group by mutableStateOf("category")
    var bucket by mutableStateOf("")
}

@Composable
private fun Report(b: Bites, filter: ReportFilter, open: (String) -> Unit) {
    val path = "/v2/me/report?range="+filter.range+if (filter.liked) "&"+query("rating" to "喜欢") else ""
    val revision = b.me.i("revision")
    var result by remember(path, b.me) { mutableStateOf<J?>(null) }
    fun load(){
        val message = b.message
        b.fetch(path) { reply ->
            if (reply.i("revision") != revision || !reply.has("report")) {
                b.error = "记录已变化，请刷新后再看报表"
            } else {
                result = reply.o("report")
                b.message = message
            }
        }
    }
    LaunchedEffect(path,b.me){load()}
    Heading("口味报表")
    Options(ranges.values.toList(), ranges.getValue(filter.range), !b.busy) { label ->
        filter.range = ranges.entries.first { it.value == label }.key
        filter.bucket = ""
    }
    val report = result
    if (report == null) {
        if (!b.busy && b.error.isNotBlank()) Secondary("重试报表"){ load() }
        return
    }
    val manualOrder=b.target.id=="manualOrder"
    if(manualOrder && !filter.liked)OrderBook(b,report,manual=true)
    Column(Modifier.fillMaxWidth().background(Mint,corners).padding(14.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text("吃过 "+report.i("count")+" 餐", style = MaterialTheme.typography.headlineSmall, color = Jade)
        val imported=report.rows("orders").count{it.s("source")=="美团订单"}
        Text("手录下单 "+(report.i("ordered")-imported)+" 笔",style=MaterialTheme.typography.titleSmall)
        if(imported>0)Text("美团下单 $imported 笔",style=MaterialTheme.typography.titleSmall)
        Text("明确喜欢 "+report.i("liked")+" 餐", style = MaterialTheme.typography.titleSmall)
        Text("有反馈 "+report.i("feedback")+" 餐", style = MaterialTheme.typography.titleSmall)
        if (report.i("count") > report.i("unpriced")) Caption("已填金额合计 "+report.money())
        if (report.i("unpriced")>0) Caption(report.i("unpriced").toString()+" 餐未填金额")
    }
    Caption("仅统计已录入的数据。下单与吃过分开统计，频次不会写入口味档案。")
    if(report.i("count")==0){
        Caption("此范围暂无就餐记录")
        Secondary("去记一餐",enabled=!b.busy){b.go(Route.Manual)}
    }
    if(!filter.liked && !manualOrder) OrderBook(b,report)
    if(b.undoId.isNotEmpty()) Secondary("撤销上次修改",enabled=!b.busy){
        b.save("undo",obj("target" to b.undoId),"已撤销",Route.Report)
    }
    Option("只看喜欢",filter.liked,!b.busy){ filter.liked = !filter.liked; filter.bucket = "" }
    Options(facets.values.toList(), facets.getValue(filter.group), !b.busy) { label ->
        filter.group = facets.entries.first { it.value == label }.key
        filter.bucket = ""
    }
    val groups = report.o("groups").o(filter.group)
    val names = groups.keys().asSequence().toList().sortedWith(compareByDescending<String>{ groups.i(it) }.thenBy{it})
    val selected = filter.bucket
    if (selected.isNotEmpty()) Secondary("清除分组") { filter.bucket = "" }
    val rows = report.rows("meals")
    for (name in names) {
        if (selected.isNotEmpty() && selected!=name) continue
        Option(name+" · "+groups.i(name)+" 条",name==selected,!b.busy) { filter.bucket = if (selected==name) "" else name }
    }
    if (selected.isNotEmpty() || names.isEmpty()) {
        val fallback = when (filter.group) {
            "day" -> "日期不明"
            "note" -> "未填原因"
            "category" -> "未分类"
            "source" -> "来源不明"
            else -> ""
        }
        Receipts(rows.filter { selected.isEmpty() || it.s(filter.group).ifBlank { fallback } == selected },open)
    }
}

@Composable
private fun FeedbackLog(b: Bites, open: (String) -> Unit) {
    Heading("反馈来源")
    Caption("只有确认过的调整会改变后续推荐。撤回反馈不会删除那一餐。")
    val suggestion = b.rank.o("feedbackSuggestion")
    val meals=b.me.rows("meals")
    val sources=suggestion.strings("sources")
    val source=meals.singleOrNull{it.id()==suggestion.s("mealId")}
    val threshold=suggestion.opt("threshold") as? Int ?:0
    val valid=suggestion.s("action")=="以后少油" && source!=null && source.id() in sources &&
        source.s("action") in listOf("","仅记录") && suggestion.s("campus")==b.f.campus &&
        suggestion.opt("config_version")==b.cfg.opt("config_version") &&
        threshold>0 && sources.size>=threshold && sources.distinct().size==sources.size &&
        sources.all{id->meals.any{it.id()==id && it.s("note")=="太油"}}
    if(valid){
        var confirm by remember(b.me,b.rank){mutableStateOf(false)}
        val ready=!b.busy && b.uncertain==null
        Column(Modifier.fillMaxWidth().background(Mint,corners).padding(14.dp),verticalArrangement=gap){
            Text("待确认 · 以后少油",color=Jade,style=MaterialTheme.typography.titleMedium)
            Caption("有 "+sources.size+" 餐标了太油。确认后优先推荐少油菜，忌口保持不变。")
            if(!confirm){
                Secondary("应用少油建议",enabled=ready){confirm=true}
            }else{
                Text("将调整关联到「"+source.s("name")+"」。可从这餐撤回。")
                Primary("确认应用",enabled=ready){
                    val proof=obj("sources" to sources,"campus" to b.f.campus,
                        "config_version" to b.cfg.get("config_version"))
                    b.save("feedback",obj("mealId" to source.id(),"action" to "以后少油",
                        "confirmSuggestion" to proof),"已应用少油建议",Route.Feedback)
                }
                Secondary("取消",enabled=ready){confirm=false}
            }
        }
        BackHandler(enabled=confirm && ready){confirm=false}
    }
    Receipts(b.me.rows("meals").filter { it.feedbackText().isNotBlank() },open)
}

@Composable
private fun ReviewRow(b: Bites, row: J, edit: () -> Unit, close: () -> Unit) {
    var confirm by remember { mutableStateOf("") }
    Heading("记录详情")
    IllustratedReceipt(row, Modifier.fillMaxWidth().background(Mint,corners).padding(16.dp), detail = true)
    if (row.s("offer").isNotBlank()) Caption("菜名、规格和金额保留确认当时的快照。")
    val other=b.me.rows("meals").firstOrNull{sameReceipt(row,it)}
    if (confirm=="merge" && other!=null){
        Text("两笔菜名、餐次、金额、来源与反馈相同。若确实为同一餐，保留当前记录，删除另一笔。")
        Primary("确认合并",enabled=!b.busy){
            b.save("meals",obj("id" to row.id(),"merge" to other.id()),"已合并为一餐",b.route)
            close()
        }
        Secondary("取消",enabled=!b.busy){confirm=""}
    } else if (confirm.isNotBlank()) {
        val remove = confirm=="meals"
        Text(if(remove) "这餐和关联反馈将从统计与推荐中移除。" else "将撤回这餐的评分、原因、备注与偏好调整，保留就餐记录。")
        Primary(if (remove) "确认删除" else "确认撤回", enabled = !b.busy) {
            val data = if(remove) obj("id" to row.id(),"delete" to true)
                else obj("mealId" to row.id(),"delete" to true)
            b.save(confirm,data,if(remove) "已删除记录" else "已撤回反馈",b.route)
        }
        Secondary("取消", enabled = !b.busy) { confirm = "" }
    } else {
        Primary("编辑记录",enabled = !b.busy,action = edit)
        if(other!=null)Secondary("合并重复记录",enabled=!b.busy){confirm="merge"}
        if(row.s("action") in listOf("以后少油","只避开这道菜")){
            Secondary("仅撤回推荐调整",enabled=!b.busy && b.uncertain==null){
                b.save("feedback",obj("mealId" to row.id(),"action" to "仅记录"),"已撤回推荐调整",b.route)
            }
        }
        if (row.feedbackText().isNotEmpty()) Secondary("撤回反馈",enabled = !b.busy){confirm="feedback"}
        Secondary("删除记录",enabled = !b.busy){confirm="meals"}
        Secondary("返回列表",enabled = !b.busy,action = close)
        ReceiptReviewLinks(b,row)
    }
}


@Composable
private fun JournalInput(label: String, text: String, enabled: Boolean, decimal: Boolean = false, update:(String)->Unit) {
    OutlinedTextField(text,update,Modifier.fillMaxWidth(),enabled = enabled,singleLine = true,
        label = { Text(label) },shape = corners,
        keyboardOptions = KeyboardOptions(keyboardType = if(decimal) KeyboardType.Decimal else KeyboardType.Text))
}

private fun cents(amount: String): Int? {
    if(!Regex("[0-9]{1,5}(\\.[0-9]{1,2})?").matches(amount)) return null
    return BigDecimal(amount).movePointRight(2).toInt().takeIf { it in 0..1_000_000 }
}

internal fun validEstimate(cfg:J,f:MealScope,result:J,fresh:Boolean):Boolean {
    val split=result.has("effect") || result.has("recordOnly")
    val samples=listOfNotNull("before","after","next".takeIf{fresh},"recordOnly".takeIf{split})
    if(result.opt("base") !is Int || result.i("base")<0 || result.s("message").isBlank() || (!fresh && !result.isNull("next")))return false
    return runCatching {
        if(split){
            val effect=result.getJSONObject("effect")
            require(effect.opt("version")==1 && effect.s("mode")==if(fresh)"create" else "edit")
            require(effect.s("summary").isNotBlank() && effect.s("action") in setOf("仅记录","以后少油","只避开这道菜"))
            for((key,pair) in listOf("record" to ("before" to "recordOnly"),"feedback" to ("recordOnly" to "after"))){
                val change=effect.getJSONObject(key)
                val from=result.getJSONObject(pair.first).rows()
                val to=result.getJSONObject(pair.second).rows()
                val slot=(0 until maxOf(from.size,to.size)).firstOrNull{from.getOrNull(it)?.id()!=to.getOrNull(it)?.id()}
                require(change.s("message").isNotBlank())
                if(slot==null)require(change.isNull("index")) else {
                    require(change.opt("index")==slot+1)
                    for((field,rows) in listOf("from" to from,"to" to to)){
                        val dish=rows.getOrNull(slot)
                        if(dish==null)require(change.isNull(field))
                        else require(change.getJSONObject(field).id()==dish.id())
                    }
                }
                require(when(change.s("kind")){
                    "first" -> slot==0 && to.isNotEmpty()
                    "alternatives" -> slot!=null && slot>0
                    "empty" -> to.isEmpty()
                    "excluded","unchanged","insufficient" -> slot==null
                    else -> false
                })
            }
        }
        for(row in listOf(result)+samples.map{result.getJSONObject(it)}){
            checkPins(cfg,row)
            require(row.s("day")==f.day && row.s("period")==f.period && row.s("campus")==f.campus)
            if(row!==result){
                val count=row.getJSONArray("items").length()
                require(count<=3 && row.s("state") in setOf("ok","filtered","pending","exhausted"))
                require((row.s("state")=="ok")== (count>0))
                row.rows().forEach{checkOffer(it,f,true)}
            }
        }
        true
    }.getOrDefault(false)
}

@Composable
private fun Estimate(trial:J) {
    fun first(key:String):String {
        val result = trial.o(key)
        return result.rows().firstOrNull()?.s("name") ?: result.s("message").ifBlank { "暂无符合条件的菜" }
    }
    Column(Modifier.fillMaxWidth().background(Mint,corners).padding(horizontal=14.dp,vertical=10.dp),
        verticalArrangement=Arrangement.spacedBy(6.dp)) {
        Text("云端试算 · 尚未保存",color = Jade,style = MaterialTheme.typography.titleMedium)
        val effect=trial.optJSONObject("effect")
        if(effect==null){
            Text("当前首选 · "+first("before"))
            Text("同样条件下 · "+first("after"))
            Caption("这是合并后的变化，无法单独判断这次反馈的影响。")
        }else{
            val editing=effect.s("mode")=="edit"
            val summary=effect.s("summary")
            Text(summary,style=MaterialTheme.typography.titleMedium)
            val record=effect.o("record").s("message")
            if(record!=summary)Caption(record)
            var expanded by remember(trial){mutableStateOf(false)}
            OutlinedButton({expanded=!expanded},modifier=Modifier.heightIn(min=48.dp)){
                Text(if(expanded)"收起对照" else "查看三步对照")
            }
            if(expanded){
                fun detail(key:String):String{
                    val row=trial.o(key).rows().firstOrNull() ?: return first(key)
                    return listOf(row.s("name"),row.location(),row.s("spec"),row.money())
                        .filter{it.isNotBlank()}.joinToString(" · ")
                }
                HorizontalDivider()
                Text("当前首选 · "+first("before"))
                Caption(detail("before"))
                Text((if(editing)"去掉这条记录的推荐影响" else "仅记录这餐")+" · "+first("recordOnly"))
                Caption(detail("recordOnly"))
                Text("同样条件下 · "+first("after"))
                Caption(detail("after"))
                effect.o("feedback").s("message").takeIf{it!=summary}?.let{Caption(it)}
            }
        }
        if (!trial.isNull("next")) {
            HorizontalDivider()
            Text("结束本餐后 · "+first("next"),color = Jade,style = MaterialTheme.typography.titleMedium)
            Caption("按当前供应和常用条件试算，实际结果会随时段和供应变化。")
        }
    }
}

@Composable
private fun Editor(b:Bites, offer:J?, previous:J?, scroll:ScrollState) {
    val manual = offer==null && previous?.s("offer").isNullOrEmpty()
    val editing = previous!=null
    val enabled = !b.busy
    val device = LocalContext.current
    val focus = LocalFocusManager.current
    val old = previous ?: J()
    val draft=remember(b.epoch,b.f,b.me.i("revision"),offer?.id(),previous?.id()){b.editor(offer,previous)}
    var name by draft.name
    var pasted by draft.pasted
    var price by draft.price
    var day by draft.day
    var period by draft.period
    var location by draft.location
    var spec by draft.spec
    var category by draft.category
    var rating by draft.rating
    var note by draft.note
    var action by draft.action
    var comment by draft.comment
    var keep by draft.keep
    var trial by remember(draft,b.cfg) { mutableStateOf<J?>(null) }
    val fresh = offer!=null
    val context = if(offer==null)b.f.request().apply{pins.forEach{put(it,b.cfg.get(it))}}
        else b.f.context(b.cfg,offer)
    val editingChoice = fresh && b.chosen?.id()==offer?.id()
    val data = obj("rating" to rating,"note" to note,"action" to action,"comment" to comment.trim())
    if(previous!=null) data.put("id",previous.id())
    if (manual) {
        data.put("name",name.trim()).put("day",day.trim()).put("period",period)
            .put("location",location.trim()).put("spec",spec.trim()).put("category",category)
            .put("priceCents",cents(price) ?: J.NULL)
        if(!editing) data.put("source",if(pasted)"粘贴" else "手填")
    } else if (offer!=null) data.put("offer",offer.id()).put("context",context)
    fun commit(){
        val after=if(editingChoice || (fresh && b.chosen==null)) MealScope(
            campus=b.f.campus,day=b.f.day,period=b.f.period,exclude=if(keep) b.f.exclude else emptySet()
        ) else null
        b.save("meals",data,if(editing) "已更新记录" else "已记入就餐记录",
            when { editing->b.route; manual->Route.Records;else->Route.Home },after)
    }
    fun preview(continueAvoiding:Boolean,simulate:Boolean=false) {
        focus.clearFocus()
        b.error=""
        if(manual) {
            val date = day.trim()
            if (name.isBlank() || name.length>100) { b.error = "请填写 1–100 字的菜名";return }
            if (date.isNotEmpty() && (runCatching { LocalDate.parse(date) }.isFailure || date>b.f.day)) {
                b.error = "请按年-月-日填写日期，不能晚于今天";return
            }
            if(price.isNotEmpty() && cents(price)==null) { b.error = "请填写 0 至 10000 元以内金额，最多两位小数";return }
        }
        if(!simulate || (manual && !editing)){
            keep=continueAvoiding
            trial=J()
            return
        }
        val body = obj("base" to b.me.i("revision"),"offer" to (offer?.id() ?: old.s("offer")), "context" to context,
            "action" to action,"keep" to continueAvoiding,"rating" to rating,"note" to note)
        if(previous!=null) body.put("mealId",previous.id())
        b.fetch("/v2/preview",body) { result ->
            val effect=result.optJSONObject("effect")
            val mismatch=effect!=null && (effect.s("offer")!=body.s("offer") ||
                effect.s("mealId")!=body.s("mealId") || effect.s("action")!=body.s("action").ifBlank{"仅记录"})
            if (mismatch || result.opt("base")!=b.me.opt("revision") || !validEstimate(b.cfg,b.f,result,fresh)) {
                trial=null
                b.error="试算不完整，请重试"
            } else {
                keep=continueAvoiding
                trial=result
            }
        }
    }

    val estimate = trial
    LaunchedEffect(estimate!=null){ scroll.scrollTo(0) }
    if(estimate==null) return JournalPage(scroll) {
        Heading(when { editing -> "编辑记录";manual -> "手填记餐";else -> "确认吃过" })
        if(manual) {
            JournalInput("菜名",name,enabled) { name=it;if(it.isEmpty())pasted=false }
            Secondary("粘贴菜名",enabled=enabled) {
                val text=runCatching {
                    device.getSystemService(android.content.ClipboardManager::class.java)?.primaryClip
                        ?.getItemAt(0)?.text?.toString()?.trim()
                }.getOrNull().orEmpty()
                if(text.isEmpty()) b.error="剪贴板暂无文字" else if(text.length>100)b.error="菜名最多 100 字"
                else {name=text;pasted=true;b.error=""}
            }
            JournalInput("日期 · 不确定可留空",day,enabled) { day=it }
            Options(b.cfg.strings("periods"),period,enabled) { period=it }
            JournalInput("金额（元，可选）",price,enabled,true) { price=it }
            JournalInput("用餐地点（可选）",location,enabled) { if(it.length<=256) location=it }
            JournalInput("规格（可选）",spec,enabled) { if(it.length<=120) spec=it }
            Caption("菜品分类 · 可选")
            Options(b.cfg.strings("categories"),category,enabled){ category=if(category==it) "" else it }
        } else {
            if(offer!=null) Caption("$day · $period · 推荐")
            Column(Modifier.fillMaxWidth().background(Mint,corners).padding(14.dp)) {
                Receipt(offer ?: old,true)
            }
        }
        HorizontalDivider()
        Text("这餐感觉如何？",style=MaterialTheme.typography.titleMedium)
        Caption("可跳过，重选可取消。评分和原因不会自动修改口味档案。")
        Options(b.cfg.strings("ratings"),rating,enabled){ rating=if(rating==it) "" else it }
        Options(b.cfg.strings("notes"),note,enabled){ note=if(note==it) "" else it }
        Text("后续推荐",style=MaterialTheme.typography.titleMedium)
        if(note=="太油")Caption("这次太油，想让它影响哪些推荐？")
        val actions=b.cfg.strings("actions").filter { !manual || it=="仅记录" || (editing && it=="以后少油") }
        Options(actions,action.ifBlank{"仅记录"},enabled){action=if(action==it) "" else it }
        if(manual){
            Option("只避开这道菜",false,false){}
            Caption("手填记录没有对应的菜单菜品，无法只避开这一道。")
        }
        Caption(when(action){
            "只避开这道菜" -> "停止推荐这一道菜，不影响同类其他菜品。"
            "以后少油" -> "优先考虑少油菜，顺序可能不变。可在「我的」里撤回。"
            else -> "仅记录，不改长期口味。近期吃过的菜会适当少推荐。"
        })
        JournalInput("补充备注（可选）",comment,enabled){ if(it.length<=120) comment=it }
        if(!manual){
            Primary(if(editing)"保存反馈" else "保存这餐",Modifier.fillMaxWidth(),enabled) { commit() }
        }
        if(!manual || editing)Secondary("试算推荐变化",Modifier.fillMaxWidth(),enabled){preview(keep,true)}
        if(manual) Primary("预览就餐记录",Modifier.fillMaxWidth(),enabled) { preview(keep) }
        else TextButton({preview(keep)},enabled=enabled){Text("预览就餐记录")}
        if (editing) Caption("保存后将重新计算报表与推荐。")
    }
    BackHandler(enabled=enabled){trial=null}
    val receipt=J((offer ?: old).toString())
    if (offer!=null) receipt.put("day",day).put("period",period).put("source","推荐")
    data.keys().forEach { key -> if (key!="context") receipt.put(key,data.get(key)) }
    Column(Modifier.fillMaxSize().imePadding()){
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(scroll)
            .padding(horizontal=18.dp,vertical=8.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
            Heading("核对这餐")
            Receipt(receipt,true)
            if (fresh && b.f.exclude.isNotEmpty()) {
                Text("临时避开 · "+b.f.exclude.joinToString("、"),style=MaterialTheme.typography.titleMedium)
                Options(listOf("继续避开","仅本餐避开"),if(keep) "继续避开" else "仅本餐避开",enabled){
                    preview(it=="继续避开",estimate.has("before"))
                }
                Caption("只调整本次使用的临时条件，不改变长期忌口。")
            }
            if (estimate.has("before")) Estimate(estimate)
            else Caption(if(manual)"尚未写入。手填记录不会清空选定的菜和本餐条件。" else "尚未保存，反馈仅自己可见。")
        }
        HorizontalDivider()
        // Allow independent scrolling if a keyboard or accessibility setting constrains the action bar.
        Row(Modifier.fillMaxWidth().heightIn(max=96.dp).verticalScroll(rememberScrollState())
            .padding(horizontal=18.dp,vertical=8.dp),
            horizontalArrangement=Arrangement.spacedBy(12.dp),verticalAlignment=Alignment.CenterVertically){
            MealAction("继续修改",Modifier.weight(1f),enabled,primary=false,enlarged=true){ trial=null }
            MealAction("确认保存",Modifier.weight(1f),enabled,primary=true,enlarged=true){commit()}
        }
    }
}

@Composable
private fun JournalPage(scroll:ScrollState,timeline:Boolean=false,content:@Composable ColumnScope.()->Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(horizontal=if(timeline)16.dp else 18.dp,vertical=if(timeline)4.dp else 14.dp),
        verticalArrangement=if(timeline)Arrangement.spacedBy(6.dp) else gap){
        content()
        Spacer(Modifier.height(16.dp))
    }
}

@Composable
fun Journal(b:Bites) {
    val filter=remember(b.route){ReportFilter()}
    var date by remember(b.route,b.f.day){mutableStateOf("")}
    val initial=remember(b.target){if(b.route==Route.Records)b.target.id else ""}
    val initialRevision=remember(b.target){b.me.i("revision")}
    var selected by remember(b.target) { mutableStateOf(initial) }
    var editing by remember(b.target,selected,b.me.i("revision")) {
        mutableStateOf(selected.isNotEmpty() && selected==initial && b.me.i("revision")==initialRevision)
    }
    val row=b.me.rows("meals").firstOrNull{it.id()==selected}
    fun close(){ b.discardDraft();if(editing) editing=false else selected="" }
    BackHandler(enabled=row!=null && !b.busy){close()}
    key(b.route,selected,editing,b.target.id,b.me.i("revision")){
        val scroll=remember{ScrollState(0)}
        val open:(String)->Unit={selected=it}
        when {
            b.route==Route.Manual -> Editor(b,null,null,scroll)
            b.route==Route.Eat -> b.target.item?.let { Editor(b,it,null,scroll) }
            row!=null && editing -> Editor(b,null,row,scroll)
            else -> JournalPage(scroll,b.route==Route.Records && row==null){
                when {
                    row!=null -> {
                        if(b.route==Route.Records)Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                            RoundAction(Icons.Outlined.Close,"返回记录列表",!b.busy,::close)
                            RoundAction(Icons.Outlined.Refresh,"刷新",!b.busy){b.refresh()}
                        }
                        ReviewRow(b,row,{editing=true},::close)
                    }
                    b.route==Route.Report -> Report(b,filter,open)
                    b.route==Route.Feedback -> FeedbackLog(b,open)
                    else -> Timeline(b,date,{date=it},open)
                }
            }
        }
    }
}
