package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.ChevronRight
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import java.time.LocalDate

internal data class ReportEntry(val record:Meal, val date:LocalDate?, val offer:Offer?) {
    val category get()=offer?.category?.ifBlank { "未分类" } ?: "未分类"
    val source get()=record.source.ifBlank { "来源不明" }
    val reason get()=record.note.ifBlank { "未填原因" }
    val liked get()=record.rating=="喜欢"
}

internal fun reportEntries(meals:List<Meal>, menu:List<Offer>):List<ReportEntry> {
    val byId=menu.associateBy { it.id }
    return meals.map { m ->
        val offer=byId[m.offer]?.takeIf { m.offer.isNotEmpty() && it.name==m.name }
        ReportEntry(m,runCatching { LocalDate.parse(m.day) }.getOrNull(),offer)
    }.sortedWith(compareByDescending<ReportEntry>{it.date}.thenByDescending{it.record.at})
}

internal enum class ReportRange(val title:String, val length:Long=0) {
    Week("近 7 天",7), Month("近 30 天",30), All("全部"), Undated("日期不明"), Selected("选中日")
}

internal fun List<ReportEntry>.inRange(today:LocalDate, range:ReportRange, selected:LocalDate?=null) =
    filter { row ->
        when(range) {
            ReportRange.All -> true
            ReportRange.Undated -> row.date==null
            ReportRange.Selected -> selected!=null && row.date==selected
            else -> row.date!=null && row.date in today.minusDays(range.length-1)..today
        }
    }

internal enum class ReportGroup(val title:String, val value:(ReportEntry)->String) {
    Name("常吃菜品",{it.record.name.trim()}), Category("类别分布",{it.category}),
    Reason("反馈原因",{it.reason}), Source("记录来源",{it.source})
}

internal fun List<ReportEntry>.byGroup(group:ReportGroup) =
    groupBy(group.value).entries.sortedByDescending { it.value.size }

@Composable private fun ReportMetric(title:String,value:String,modifier:Modifier,active:Boolean,click:(()->Unit)?=null) {
    val interactive=if(click!=null) modifier.clickable(onClick=click) else modifier
    Column(interactive.padding(vertical=9.dp),horizontalAlignment=Alignment.CenterHorizontally) {
        Label(value,15,if(active) Jade else Ink,true)
        Label(title,11,if(active) Jade else Grey)
    }
}

@Composable internal fun MealReportPage(s:AppState,selected:LocalDate?,close:()->Unit) {
    val rows=remember(s.me.meals,s.menu){ reportEntries(s.me.meals,s.menu) }
    var range by remember(selected) { mutableStateOf(if(selected==null) ReportRange.Month else ReportRange.Selected) }
    var likes by remember { mutableStateOf(false) }
    var group by remember { mutableStateOf(ReportGroup.Name) }
    var bucket by remember { mutableStateOf<String?>(null) }
    val scroll=rememberScrollState()
    val dated=rows.inRange(s.day,range,selected)
    val filtered=if(likes) dated.filter { it.liked } else dated
    val groups=filtered.byGroup(group)
    val detail=filtered.filter { bucket==null || group.value(it)==bucket }
    var groupLimit by remember(range,likes,group) { mutableIntStateOf(6) }
    var recordLimit by remember(range,likes,group,bucket) { mutableIntStateOf(8) }
    LaunchedEffect(bucket,range,likes,group) { scroll.scrollTo(0) }
    fun back() { if(bucket==null) close() else bucket=null }
    BackHandler(enabled=s.modal.isEmpty()) { back() }
    Column(Modifier.fillMaxSize().padding(horizontal=18.dp).padding(top=9.dp)) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            Glyph(Icons.AutoMirrored.Outlined.ArrowBack,"返回"){back()}
            Label("口味报表",16,strong=true,modifier=Modifier.weight(1f))
            Label("仅本机记录",11,Grey)
        }
        Column(Modifier.weight(1f).verticalScroll(scroll).padding(bottom=50.dp)) {
            Space(8)
            val ranges=ReportRange.entries.filter {
                when(it) {
                    ReportRange.Undated -> rows.any { r -> r.date==null }
                    ReportRange.Selected -> selected!=null
                    else -> true
                }
            }
            Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                ranges.forEach { option ->
                    Chip(if(option==ReportRange.Selected) selected.toString() else option.title,chosen=range==option){
                        range=option;bucket=null
                    }
                }
            }
            Space()
            Row(Modifier.fillMaxWidth().clip(R8).background(Tint)) {
                ReportMetric("下单","未接入",Modifier.weight(1f),false)
                ReportMetric("确认吃过","${dated.size} 次",Modifier.weight(1f),!likes) {likes=false;bucket=null}
                ReportMetric("明确喜欢","${dated.count{it.liked}} 次",Modifier.weight(1f),likes) {likes=true;bucket=null}
            }
            Space(7)
            Label("点上方次数可切换范围。喜欢仅统计明确评价，常吃不会改变档案。",11,Grey)
            Space()
            Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(6.dp)) {
                ReportGroup.entries.forEach { g ->
                    Chip(g.title,chosen=g==group){group=g;bucket=null}
                }
            }
            Space()
            if(bucket==null && groups.isNotEmpty()) {
                Section("共 ${filtered.size} 条")
                Label("点统计项，查看对应的就餐记录。",11,Grey)
                groups.take(groupLimit).forEach { (name,items) ->
                    Row(Modifier.fillMaxWidth().clickable { bucket=name }.padding(vertical=9.dp),
                        verticalAlignment=Alignment.CenterVertically) {
                        Label(name,13,modifier=Modifier.weight(1f),max=2)
                        Space()
                        Box(Modifier.weight(1f).height(6.dp).clip(R8).background(Mint)) {
                            Box(Modifier.fillMaxHeight().fillMaxWidth(items.size.toFloat()/filtered.size).background(Jade))
                        }
                        Space()
                        Label("${items.size} 次",12,Grey)
                        Icon(Icons.Outlined.ChevronRight,null,Modifier.size(15.dp),tint=Grey)
                    }
                }
                if(groups.size>groupLimit) Chip("更多统计") { groupLimit+=6 }
            }
            if(bucket!=null) Section(bucket.orEmpty()+" · ${detail.size} 条","取消筛选"){bucket=null}
            if(detail.isEmpty()) {
                Space()
                Label(if(likes) "当前筛选下还没有喜欢的记录" else "当前筛选下还没有就餐记录",14,strong=true)
                Space(6)
                Label("可以改选日期或切换到全部确认记录。",12,Grey)
            } else {
                Section("原始记录")
                Label("点记录可修正或删除，报表会自动重算。",11,Grey)
                detail.take(recordLimit).forEach { row ->
                    val m=row.record
                    Row(Modifier.fillMaxWidth().clickable { s.record(row.offer,m) }.padding(vertical=11.dp),
                        verticalAlignment=Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Label(m.name,14,strong=true,max=2)
                            Label(listOf(row.date?.toString()?:"日期不明",m.period,row.source,row.category)
                                .joinToString(" · "),11,Grey)
                        }
                        Label(m.rating.ifBlank { "未评价" },12,if(row.liked) Jade else Grey)
                        Icon(Icons.Outlined.ChevronRight,null,Modifier.size(16.dp),tint=Grey)
                    }
                    HorizontalDivider(color=Line)
                }
                if(detail.size>recordLimit) Chip("更多记录") { recordLimit+=8 }
            }
        }
    }
}
