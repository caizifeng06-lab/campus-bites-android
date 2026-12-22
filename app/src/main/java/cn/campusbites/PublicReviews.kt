@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.UUID

private const val ROOT="/v2/reviews/"
private fun score(value:Double)=String.format(Locale.ROOT,"%.1f",value)
internal fun J.ratingLabel():String{
    val n=opt("count") as? Int ?:return "评分暂不可用"
    val avg=(opt("average") as? Number)?.toDouble()
    return when{
        n<0->"评分暂不可用"
        n==0->"暂无评分"
        n<5 || s("sample")=="样本少"->"$n 人 · 样本少"
        avg==null || avg !in 1.0..5.0->"评分暂不可用"
        else->score(avg)+" 分 · $n 人"
    }
}

@Composable
internal fun RatingLabel(summary:J?){
    if(summary!=null)FlowRow(horizontalArrangement=Arrangement.spacedBy(10.dp)){
        Text(summary.ratingLabel(),color=Muted,style=MaterialTheme.typography.bodySmall)
        summary.s("branchCode").takeIf{it.isNotBlank()}?.let{
            Text("分店编号 "+it,color=Muted,style=MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
internal fun PlaceReviewLink(b:Bites,place:String,meal:String=""){
    if(validId(place))TextButton({
        b.open(Target(Route.PlaceReviews,obj("meal" to meal),place))
    },Modifier.heightIn(min=48.dp),enabled=!b.busy){Text("评店铺")}
}

@Composable
internal fun OfferRatings(item:J,includeStore:Boolean=true){
    val dish=item.optJSONObject("ratingSummary")
    val store=item.optJSONObject("placeRatingSummary").takeIf{includeStore}
    if(dish==null && store==null)return
    FlowRow(horizontalArrangement=Arrangement.spacedBy(12.dp)){
        if(dish!=null)Text("菜品 "+dish.ratingLabel(),style=MaterialTheme.typography.bodySmall,color=Muted)
        if(store!=null)Text("店铺 "+store.ratingLabel(),style=MaterialTheme.typography.bodySmall,color=Muted)
    }
}

@Composable
internal fun OfferReviewLink(b:Bites,offer:String,meal:String=""){
    if(validId(offer))TextButton({
        b.open(Target(Route.OfferReviews,obj("meal" to meal),offer))
    },enabled=!b.busy){Text("评这道菜")}
}

@Composable
internal fun ReceiptReviewLinks(b:Bites,row:J){
    if(!validId(row.s("offer")))return
    FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
        PlaceReviewLink(b,row.s("placeId"),row.id())
        OfferReviewLink(b,row.s("offer"),row.id())
    }
}

@Composable
private fun Summary(summary:J){
    Column(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(16.dp)).padding(14.dp),
        verticalArrangement=Arrangement.spacedBy(6.dp)){
        Text(summary.ratingLabel(),style=MaterialTheme.typography.titleMedium)
        if(summary.i("count")<5 || summary.s("sample")!="充足")return@Column
        val distribution=summary.optJSONArray("distribution")
        if(distribution!=null && distribution.length()==5){
            val numbers=List(5){distribution.optInt(it,-1)}
            if(numbers.all{it>=0} && numbers.sum()==summary.i("count")){
                for(idx in 4 downTo 0){
                    Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)){
                        Text("${idx+1} 星 · ${numbers[idx]} 人",style=MaterialTheme.typography.bodySmall)
                        Box(Modifier.weight(1f).height(5.dp).background(MaterialTheme.colorScheme.outlineVariant,RoundedCornerShape(4.dp))){
                            Box(Modifier.fillMaxWidth(numbers[idx].toFloat()/summary.i("count")).fillMaxHeight()
                                .background(Jade,RoundedCornerShape(4.dp)))
                        }
                    }
                }
            }
        }
        val trend=summary.o("trend")
        if(trend.i("recentCount")>=5 && trend.i("previousCount")>=5)
            Text("近 ${trend.i("days")} 天 ${score(trend.getDouble("recent"))} 分 · 上期 ${score(trend.getDouble("previous"))} 分",
                style=MaterialTheme.typography.bodySmall)
        else Text("两期样本不足，暂不展示趋势",style=MaterialTheme.typography.bodySmall,color=Muted)
        summary.rows("tags").groupBy{it.s("kind")}.forEach{(label,rows)->
            FlowRow(horizontalArrangement=Arrangement.spacedBy(10.dp)){
                Text(label,style=MaterialTheme.typography.bodySmall,color=Muted)
                rows.forEach{Text(it.s("name")+" · "+it.i("count")+"/"+it.i("total"),style=MaterialTheme.typography.bodySmall)}
            }
        }
    }
}

private fun request(revision:Int,id:String)=obj("baseRevision" to revision,"requestId" to id)

@Composable
internal fun RatingEditor(b:Bites,mine:J,tags:List<String>,meal:String,cancel:()->Unit,submit:(J)->Unit){
    val existing=mine.i("stars") in 1..5
    var stars by remember{mutableIntStateOf(mine.i("stars"))}
    var selected by remember{mutableStateOf(mine.strings("tags").toSet())}
    var comment by remember{mutableStateOf(mine.s("comment"))}
    var link by remember{mutableStateOf(false)}
    var confirm by remember{mutableStateOf(false)}
    val key=remember(stars,selected,comment,link){UUID.randomUUID().toString()}
    val focus=LocalFocusManager.current
    val editable=!b.busy && !confirm && !b.reviewNeedsRefresh
    BackHandler{if(!b.busy){if(confirm)confirm=false else cancel()}}
    Text("匿名公开星级及你选择的内容。个人笔记、口味档案不会公开。",style=MaterialTheme.typography.bodySmall,color=Muted)
    if(confirm){
        Column(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(14.dp)).padding(14.dp),
            verticalArrangement=Arrangement.spacedBy(6.dp)){
            Text((listOf("$stars 星")+selected).joinToString(" · "),style=MaterialTheme.typography.titleMedium)
            if(comment.isNotBlank())Text(comment.trim(),color=Ink,style=MaterialTheme.typography.bodyMedium)
            if(link)Text("自报吃过",style=MaterialTheme.typography.bodySmall,color=Muted)
        }
        Text("确认匿名公开 $stars 星评价？",style=MaterialTheme.typography.titleSmall)
        Primary("确认发布",enabled=!b.busy && !b.reviewNeedsRefresh){
            val data=request(mine.i("revision"),key).put("stars",stars).put("tags",A(selected)).put("comment",comment.trim())
            if(link)data.put("mealId",meal)
            submit(data)
        }
        TextButton({confirm=false},enabled=!b.busy){Text("取消")}
        return
    }
    FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
        for(n in 1..5)FilterChip(selected=stars==n,onClick={stars=n},enabled=editable,label={Text("$n 星")})
    }
    if(tags.isNotEmpty()){
        Text("标签选填，最多 3 个",style=MaterialTheme.typography.bodySmall,color=Muted)
        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
            tags.forEach{tag->
                FilterChip(selected=tag in selected,enabled=editable && (tag in selected || selected.size<3),
                    onClick={selected=if(tag in selected)selected-tag else selected+tag},label={Text(tag)})
            }
        }
    }
    OutlinedTextField(comment,{comment=it.take(120)},Modifier.fillMaxWidth(),enabled=editable,
        label={Text("短评（选填）")},supportingText={Text("请勿填写姓名或联系方式 · ${comment.length}/120")},maxLines=4)
    if(validId(meal))FilterChip(selected=link,enabled=editable,onClick={link=!link},label={Text("关联这餐，仅标注自报吃过")})
    Primary(if(existing)"保存修改" else "发布评价",enabled=editable && stars in 1..5){
        focus.clearFocus()
        confirm=true
    }
    TextButton(cancel,enabled=!b.busy){Text("取消")}
}

private val states=mapOf("visible" to "已公开","hidden" to "已隐藏","appealed" to "申诉中","pending" to "待审核","withdrawn" to "已撤回")

@Composable
private fun ReviewText(row:J){
    val label=listOfNotNull("${row.i("stars")} 星",if(row.optBoolean("selfReported"))"自报吃过" else null)
    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
        Text(label.joinToString(" · "),style=MaterialTheme.typography.titleSmall)
        if(row.optLong("at")>0)Text(Instant.ofEpochMilli(row.optLong("at")).atOffset(ZoneOffset.ofHours(8))
            .format(DateTimeFormatter.ofPattern("yyyy-MM-dd")),style=MaterialTheme.typography.bodySmall,color=Muted)
    }
    if(row.strings("tags").isNotEmpty())Text(row.strings("tags").joinToString(" · "),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(row.s("comment").isNotBlank())Text(row.s("comment"),style=MaterialTheme.typography.bodyMedium)
}

@Composable
private fun ExplainAction(b:Bites,row:J,label:String,confirm:String,cancel:()->Unit,submit:(J)->Unit){
    var reason by remember{mutableStateOf("")}
    val key=remember(reason){UUID.randomUUID().toString()}
    OutlinedTextField(reason,{reason=it.take(120)},Modifier.fillMaxWidth(),enabled=!b.busy,maxLines=3,label={Text(label)})
    Row(verticalAlignment=Alignment.CenterVertically){
        Primary(confirm,enabled=reason.isNotBlank()&&!b.busy){submit(request(row.i("revision"),key).put("reason",reason.trim()))}
        TextButton(cancel,enabled=!b.busy){Text("取消")}
    }
}

@Composable
private fun ReportReview(b:Bites,row:J,done:()->Unit){
    var report by remember(row.id(),row.i("revision")){mutableStateOf<String?>(null)}
    val key=remember(report){UUID.randomUUID().toString()}
    if(report==null)TextButton({report=""},enabled=!b.busy){Text("举报")}
    else {
        Text("仅举报不当内容，低分本身不违规。",style=MaterialTheme.typography.bodySmall)
        FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            for(reason in listOf("隐私","辱骂"))FilterChip(selected=report==reason,enabled=!b.busy,
                onClick={report=reason},label={Text(reason)})
        }
        Row(verticalAlignment=Alignment.CenterVertically){
            Primary("确认举报",enabled=!b.busy && !report.isNullOrEmpty()){
                b.reviews(ROOT+row.id()+"/report",request(row.i("revision"),key).put("reason",report)){
                    report=null
                    done()
                }
            }
            TextButton({report=null},enabled=!b.busy){Text("取消")}
        }
    }
}

internal fun reviewPage(data:J,id:String,kind:String,previous:J?=null):J{
    val target=data.o("target")
    if(target.id()!=id || target.s("kind")!=kind || target.s("name").isBlank() || target.s("campus").isBlank() ||
        data.opt("rating_version") !is Int || data.i("rating_version")<1 || data.optJSONArray("items")==null ||
        data.o("summary").opt("count") !is Int)throw CloudError(0,"invalid_response")
    if(kind=="offer" && (!validId(target.s("placeId")) || target.s("place").isBlank()))
        throw CloudError(0,"invalid_response")
    if(previous!=null && listOf("id","campus","kind","placeId","spec","stall").any{
            previous.o("target").s(it)!=target.s(it)})throw CloudError(409,"stale_cursor")
    if(previous!=null && previous.i("rating_version")!=data.i("rating_version"))throw CloudError(409,"stale_cursor")
    val items=previous?.rows().orEmpty()+data.rows()
    if(items.distinctBy{it.id()}.size!=items.size || items.any{
            listOf("uid","user","author","mealId","username").any(it::has) ||
            !validId(it.id()) || it.i("revision")<1 || it.i("stars") !in 1..5 || it.s("status")!="visible"
        })throw CloudError(0,"invalid_response")
    if(previous!=null)data.put("items",A(items))
    return data
}

@Composable
private fun MyReview(b:Bites,page:J,path:String,editor:Boolean,toggle:(Boolean)->Unit,refresh:()->Unit){
    val mine=page.o("mine")
    var action by remember(mine.s("status"),mine.i("revision")){mutableStateOf("")}
    val key=remember(action){UUID.randomUUID().toString()}
    val status=mine.s("status")
    fun success(){action="";toggle(false);refresh()}
    if(editor){
        RatingEditor(b,mine,page.strings("tags"),b.target.item?.s("meal").orEmpty(),{toggle(false)}){payload->
            b.reviews(path,payload,"PUT"){success()}
        }
        return
    }
    if(status.isNotBlank())Text("我的评价 · "+(states[status]?:"请刷新"),style=MaterialTheme.typography.titleSmall,color=Jade)
    if(status.isBlank() || status=="withdrawn"){
        Primary("写评价",enabled=!b.busy && !b.reviewNeedsRefresh){
            if(!b.member)b.open(b.target.copy(route=if(b.route==Route.OfferReviews) Route.WriteOffer else Route.WritePlace))
            else toggle(true)
        }
        return
    }
    ReviewText(mine)
    if(mine.s("reason").isNotBlank())Text(mine.s("reason"),style=MaterialTheme.typography.bodySmall,color=Muted)
    when(action){
        "appeal"->ExplainAction(b,mine,"申诉理由","确认申诉",{action=""}){
            b.reviews(ROOT+mine.id()+"/appeal",it){success()}
        }
        "withdraw"->{
            Text("撤回后不再公开，也不再计入评分。")
            Row(verticalAlignment=Alignment.CenterVertically){
                Primary("确认撤回",enabled=!b.busy && !b.reviewNeedsRefresh){
                    b.reviews(path,request(mine.i("revision"),key),"DELETE"){success()}
                }
                TextButton({action=""},enabled=!b.busy){Text("取消")}
            }
        }
        else->FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            if(mine.optBoolean("canEdit"))Secondary("修改评价",enabled=!b.busy && !b.reviewNeedsRefresh){toggle(true)}
            if(mine.optBoolean("canAppeal"))Secondary("提交申诉",enabled=!b.busy){action="appeal"}
            TextButton({action="withdraw"},enabled=!b.busy && !b.reviewNeedsRefresh){Text("撤回评价")}
        }
    }
}

@Composable
private fun ReviewLoading(){
    Text("正在加载评价…", Modifier.semantics { liveRegion=LiveRegionMode.Polite }
        .padding(vertical=12.dp), color=Muted, style=MaterialTheme.typography.bodyMedium)
}

@Composable
internal fun PublicReviews(b:Bites){
    val id=b.target.id
    val kind=if(b.route==Route.OfferReviews || b.route==Route.WriteOffer)"offer" else "place"
    val path=ROOT+kind+"/"+id
    var sort by remember{mutableStateOf("recent")}
    var page by remember(id,b.me){mutableStateOf<J?>(null)}
    var editor by remember(id,b.me){mutableStateOf(false)}
    var notice by remember{mutableStateOf("")}
    val scroll=rememberScrollState()
    fun load(order:String=sort,more:Boolean=false,after:String=""){
        val old=if(more)page else null
        val params=if(old!=null)query("sort" to order,"cursor" to old.s("next")) else query("sort" to order)
        if(!more){page=null;editor=false}
        notice=after
        b.reviews("$path?$params"){response->
            page=b.reviewReadBack(response,id,kind,old)
            sort=order
        }
    }
    LaunchedEffect(id,b.me){load()}
    Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(18.dp,8.dp),
        verticalArrangement=Arrangement.spacedBy(10.dp)){
        Row(verticalAlignment=Alignment.CenterVertically){
            Text(if(kind=="offer")"菜品口碑" else "店铺口碑",Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.headlineMedium)
            TextButton({load()},enabled=!b.busy){Text("刷新评价")}
        }
        if(notice.isNotBlank())Text(notice,color=Jade)
        if(b.reviewNeedsRefresh && !b.busy && page!=null)Text("旧稿已暂停，请先刷新评价。",color=Muted)
        if(page==null && b.busy)ReviewLoading()
        page?.let{p->
            val target=p.o("target")
            Text(target.s("campus")+" · "+target.s("name"),style=MaterialTheme.typography.titleMedium)
            if(kind=="offer")Text(listOf(target.s("place").placeText(),target.s("stall").ifBlank{"窗口待核实"},
                target.s("spec").ifBlank{"规格待核实"}).joinToString(" · "),style=MaterialTheme.typography.bodyMedium)
            target.s("branchHint").takeIf{it.isNotBlank()}?.let{
                Text(it,style=MaterialTheme.typography.bodySmall,color=Muted)
            }
            if(!editor)Summary(p.o("summary"))
            if(!b.member || b.me.s("role")=="student"){
                MyReview(b,p,path,editor,{editor=it}){load()}
            }
            if(!editor){
                HorizontalDivider()
                FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    for((key,label) in listOf("recent" to "近期","related" to "相关","low" to "低分")){
                        FilterChip(selected=sort==key,enabled=!b.busy,onClick={load(key)},label={Text(label)})
                    }
                }
                for(row in p.rows().filterNot{it.optBoolean("mine") || it.id()==p.o("mine").id()}){
                    key(row.id()){
                        ReviewText(row)
                        if(row.optBoolean("canReport"))ReportReview(b,row){load(after="已提交举报")}
                        HorizontalDivider()
                    }
                }
                if(p.s("next").isNotBlank())Secondary("加载更多评价",enabled=!b.busy){load(more=true)}
            }
        }
        Spacer(Modifier.height(20.dp))
    }
}

@Composable
internal fun MyReviews(b:Bites){
    val campus=b.f.campus
    if(b.me.s("role")!="student"){
        Text("请用学生账号查看本人的评价",Modifier.padding(18.dp))
        return
    }
    var page by remember(campus,b.me){mutableStateOf<J?>(null)}
    var kind by remember(campus,b.me){mutableStateOf("")}
    fun load(filter:String=kind,more:Boolean=false){
        val previous=if(more)page else null
        val params=buildList{
            add("campus" to campus)
            if(filter.isNotEmpty())add("kind" to filter)
            if(previous!=null)add("cursor" to previous.s("next"))
        }
        if(!more)page=null
        kind=filter
        b.reviews(ROOT+"mine?"+query(*params.toTypedArray())){data->
            val rows=previous?.rows().orEmpty()+data.rows()
            if(previous!=null && previous.optLong("rating_version")!=data.optLong("rating_version"))
                throw CloudError(409,"stale_cursor")
            if(data.s("campus")!=campus || data.optJSONArray("items")==null ||
                rows.distinctBy{it.id()}.size!=rows.size || rows.any{
                    val target=it.o("target")
                    !it.optBoolean("mine") || !validId(it.id()) || !validId(target.id()) ||
                        target.s("campus")!=campus || target.s("kind") !in listOf("offer","place") ||
                        (filter!="" && target.s("kind")!=filter)
                })throw CloudError(0,"invalid_response")
            page=data.put("items",A(rows))
        }
    }
    LaunchedEffect(campus,b.me){load()}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(18.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){
        item{
            Row(verticalAlignment=Alignment.CenterVertically){
                Text("我的评价",Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.headlineMedium)
                TextButton({load()},enabled=!b.busy){Text("刷新评价")}
            }
            Text("$campus · 仅显示你主动提交的评价",style=MaterialTheme.typography.bodySmall,color=Muted)
            FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                for((key,label) in listOf("" to "全部","offer" to "菜品","place" to "店铺")){
                    FilterChip(selected=kind==key,onClick={load(key)},enabled=!b.busy,label={Text(label)})
                }
            }
            if(page==null && b.busy)ReviewLoading()
            if(page?.rows()?.isEmpty()==true)Text("暂无评价",Modifier.padding(vertical=18.dp))
        }
        items(page?.rows().orEmpty(),key={it.id()}){row->
            val target=row.o("target")
            val offer=target.s("kind")=="offer"
            Column(verticalArrangement=Arrangement.spacedBy(6.dp)){
                HorizontalDivider()
                Text(target.s("name"),style=MaterialTheme.typography.titleMedium)
                if(offer)Text(listOf(target.s("place").placeText(),target.s("stall"),target.s("spec")).filter{it.isNotBlank()}
                    .joinToString(" · "),color=Muted,style=MaterialTheme.typography.bodySmall)
                if(target.s("branchHint").isNotEmpty())Text(target.s("branchHint"),style=MaterialTheme.typography.bodySmall,color=Muted)
                ReviewText(row)
                Row(verticalAlignment=Alignment.CenterVertically){
                    Text(states[row.s("status")]?:"请刷新",Modifier.weight(1f),style=MaterialTheme.typography.bodySmall,color=Muted)
                    TextButton({b.open(Target(if(offer)Route.OfferReviews else Route.PlaceReviews,id=target.id()))},
                        enabled=!b.busy){Text("管理评价")}
                }
            }
        }
        if(!page?.s("next").isNullOrEmpty())item{Secondary("加载更多评价",enabled=!b.busy){load(more=true)}}
    }
}

private val actions=mapOf("approve" to "通过","hide" to "隐藏","dismiss" to "驳回举报","restore" to "恢复","reject" to "驳回")

@Composable
internal fun RatingQueue(b:Bites){
    val campus=b.f.campus
    if(b.me.s("role")!="maintainer" || campus !in b.me.strings("scopes")){
        Text("无权审核当前校区",Modifier.padding(18.dp))
        return
    }
    var page by remember(campus,b.me){mutableStateOf<J?>(null)}
    fun load(cursor:String=""){
        val params=if(cursor=="")query("campus" to campus) else query("campus" to campus,"cursor" to cursor)
        b.reviews(ROOT+"queue?"+params){data->
            if(data.rows().any{!validId(it.id()) || it.o("target").s("campus")!=campus})throw CloudError(0,"invalid_response")
            page=data
        }
    }
    LaunchedEffect(campus,b.me){load()}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(18.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
        item{
            Row(verticalAlignment=Alignment.CenterVertically){
                Text("评价审核",Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.headlineMedium)
                TextButton({load()},enabled=!b.busy){Text("刷新评价")}
            }
            Text("$campus · 低分本身不违规，申诉由另一位维护者复核。",style=MaterialTheme.typography.bodySmall,color=Muted)
            if(page==null && b.busy)ReviewLoading()
            if(page?.rows()?.isEmpty()==true)Text("暂无待处理评价",Modifier.padding(vertical=18.dp))
        }
        items(page?.rows().orEmpty(),key={it.id()}){row->
            var action by remember(row){mutableStateOf("")}
            Column(verticalArrangement=Arrangement.spacedBy(8.dp)){
                HorizontalDivider()
                val target=row.o("target")
                Text(target.s("name"),style=MaterialTheme.typography.titleMedium)
                Text(if(target.s("kind")=="offer")"菜品 · "+target.location()+" · "+target.s("spec") else "店铺",
                    color=Muted,style=MaterialTheme.typography.bodySmall)
                ReviewText(row)
                for(field in listOf("reason","appeal"))if(row.s(field).isNotBlank())Text(row.s(field),color=Muted)
                if(action=="")FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    row.strings("actions").forEach{a->
                        actions[a]?.let{label->Secondary(label,enabled=!b.busy){action=a}}
                    }
                }else{
                    Text("处理方式 · "+actions[action])
                    ExplainAction(b,row,"处理理由","确认处理",{action=""}){body->
                        b.reviews(ROOT+row.id()+"/decide",body.put("action",action)){
                            page=null
                            load()
                        }
                    }
                }
            }
        }
        page?.s("next")?.takeIf{it.isNotEmpty()}?.let{next->
            item{Secondary("下一页",enabled=!b.busy){load(next)}}
        }
    }
}
