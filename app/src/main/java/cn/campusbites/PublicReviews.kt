@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ChevronRight
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Flag
import androidx.compose.material.icons.outlined.Restaurant
import androidx.compose.material.icons.outlined.Storefront
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.contentDescription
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
    if(validId(place))OutlinedButton({
        b.open(Target(Route.PlaceReviews,obj("meal" to meal),place))
    },Modifier.heightIn(min=48.dp),enabled=!b.busy){Text("评店铺")}
}

@Composable
internal fun OfferReviewLink(b:Bites,offer:String,meal:String=""){
    if(validId(offer))OutlinedButton({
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
private fun ReviewCard(modifier:Modifier=Modifier,content:@Composable ColumnScope.()->Unit){
    PlanCard(modifier){
        Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(8.dp),content=content)
    }
}

@Composable
private fun TagPills(tags:List<String>){
    if(tags.isEmpty())return
    FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
        tags.forEach{label->
            Text(label,Modifier.background(Mint,RoundedCornerShape(9.dp)).padding(9.dp,4.dp),
                color=Color(0xFF993018),style=MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
private fun Summary(summary:J){
    RatingOverview(summary)
    if(summary.publishedAverage()==null || summary.s("sample")!="充足")return
    summary.rows("tags").groupBy{it.s("kind")}.forEach{(kind,rows)->
        FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            Text(kind,Modifier.align(Alignment.CenterVertically),style=MaterialTheme.typography.labelSmall,color=Muted)
            TagPills(rows.map{it.s("name")+" · "+it.i("count")+"/"+it.i("total")})
        }
    }
    val trend=summary.o("trend")
    if(trend.i("recentCount")>=5 && trend.i("previousCount")>=5 && trend.has("recent") && trend.has("previous"))
        Text("近 ${trend.i("days")} 天 ${score(trend.getDouble("recent"))} 分 · 上期 ${score(trend.getDouble("previous"))} 分",
            style=MaterialTheme.typography.bodySmall)
    else Text("两期样本不足，暂不展示趋势",style=MaterialTheme.typography.bodySmall,color=Muted)
}

@Composable
private fun PrivacyNote(){
    Row(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(14.dp)).padding(12.dp),
        horizontalArrangement=Arrangement.spacedBy(8.dp)){
        Icon(Icons.Outlined.Shield,null,Modifier.size(20.dp),tint=Jade)
        Text("匿名公开星级及你选择的内容。个人笔记、口味档案不会公开。",
            style=MaterialTheme.typography.bodySmall,color=Ink)
    }
}

private fun request(revision:Int,id:String)=obj("baseRevision" to revision,"requestId" to id)

@Composable
internal fun RatingEditor(b:Bites,mine:J,tags:List<String>,meal:String,cancel:()->Unit,submit:(J)->Unit){
    val existing=mine.i("stars") in 1..5 && mine.s("status")!="withdrawn"
    var stars by remember{mutableIntStateOf(if(existing)mine.i("stars") else 0)}
    var selected by remember{mutableStateOf(if(existing)mine.strings("tags").toSet() else emptySet())}
    var comment by remember{mutableStateOf(if(existing)mine.s("comment") else "")}
    var link by remember{mutableStateOf(false)}
    var confirm by remember{mutableStateOf(false)}
    val key=remember(stars,selected,comment,link){UUID.randomUUID().toString()}
    val focus=LocalFocusManager.current
    val editable=!b.busy && !confirm && !b.reviewNeedsRefresh
    BackHandler{if(!b.busy){if(confirm)confirm=false else cancel()}}
    if(confirm){
        PrivacyNote()
        Column(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(14.dp)).padding(14.dp),
            verticalArrangement=Arrangement.spacedBy(6.dp)){
            StarRow(stars.toDouble())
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
        OutlinedButton({confirm=false},enabled=!b.busy){Text("取消")}
        return
    }
    StarInput(stars,editable){stars=it}
    if(tags.isNotEmpty()){
        Text("标签选填，最多 3 个",style=MaterialTheme.typography.bodySmall,color=Muted)
        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
            tags.forEach{tag->
                FilterChip(selected=tag in selected,enabled=editable && (tag in selected || selected.size<3),
                    shape=RoundedCornerShape(14.dp),
                    colors=FilterChipDefaults.filterChipColors(selectedContainerColor=Mint,selectedLabelColor=Jade),
                    onClick={selected=if(tag in selected)selected-tag else selected+tag},label={Text(tag)})
            }
        }
    }
    OutlinedTextField(comment,{comment=it.take(120)},Modifier.fillMaxWidth(),enabled=editable,
        shape=RoundedCornerShape(12.dp),label={Text("短评（选填）")},placeholder={Text("哪一点值得分享？")},
        supportingText={Text("请勿填写姓名或联系方式 · ${comment.length}/120")},minLines=3,maxLines=4)
    if(validId(meal))FilterChip(selected=link,enabled=editable,onClick={link=!link},label={Text("关联这餐，仅标注自报吃过")})
    PrivacyNote()
    Button(onClick={focus.clearFocus();confirm=true},enabled=editable && stars in 1..5,
        modifier=Modifier.fillMaxWidth().heightIn(min=50.dp),shape=RoundedCornerShape(14.dp)){
        Icon(Icons.Outlined.Visibility,null,Modifier.size(20.dp))
        Spacer(Modifier.width(8.dp))
        Text(if(existing)"预览修改" else "预览评价")
    }
    Secondary("取消",Modifier.fillMaxWidth(),enabled=!b.busy,action=cancel)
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
        OutlinedButton(cancel,enabled=!b.busy){Text("取消")}
    }
}

@Composable
private fun ReportReview(b:Bites,row:J,cancel:()->Unit,done:()->Unit){
    var report by remember(row.id(),row.i("revision")){mutableStateOf<String?>(null)}
    val key=remember(report){UUID.randomUUID().toString()}
    Column(verticalArrangement=Arrangement.spacedBy(8.dp)){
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
            OutlinedButton(cancel,enabled=!b.busy){Text("取消")}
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
private fun MyReview(b:Bites,page:J,path:String,refresh:()->Unit){
    val mine=page.o("mine")
    var action by remember(mine.s("status"),mine.i("revision")){mutableStateOf("")}
    val key=remember(action){UUID.randomUUID().toString()}
    val status=mine.s("status")
    fun success(){action="";refresh()}
    Text("我的评价 · "+(states[status]?:"请刷新"),style=MaterialTheme.typography.titleSmall,color=Jade)
    if(status.isBlank() || status=="withdrawn")return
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
                OutlinedButton({action=""},enabled=!b.busy){Text("取消")}
            }
        }
        else->FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
            if(mine.optBoolean("canAppeal"))Secondary("提交申诉",enabled=!b.busy){action="appeal"}
            OutlinedButton({action="withdraw"},enabled=!b.busy && !b.reviewNeedsRefresh){Text("撤回评价")}
        }
    }
}

@Composable
private fun ReviewLoading(){
    Text("正在加载评价…", Modifier.semantics { liveRegion=LiveRegionMode.Polite }
        .padding(vertical=12.dp), color=Muted, style=MaterialTheme.typography.bodyMedium)
}

@Composable
private fun ReviewAction(label:String,enabled:Boolean,modifier:Modifier=Modifier,
                         edit:Boolean=false,action:()->Unit){
    OutlinedButton(action,modifier.heightIn(min=48.dp),enabled=enabled,shape=RoundedCornerShape(14.dp),
        border=BorderStroke(1.dp,Color(0xFFF2D5BD)),
        colors=ButtonDefaults.outlinedButtonColors(containerColor=Mint,contentColor=Color(0xFFA43119)),
        contentPadding=PaddingValues(10.dp,6.dp)){
        if(edit)Icon(Icons.Outlined.Edit,null,Modifier.size(17.dp))
        Text(label,Modifier.padding(horizontal=4.dp),style=MaterialTheme.typography.titleSmall)
        if(!edit)Icon(Icons.Outlined.ChevronRight,null,Modifier.size(17.dp))
    }
}

@Composable
private fun AnonymousReview(b:Bites,row:J,index:Int,done:()->Unit){
    val date=if(row.optLong("at")>0) Instant.ofEpochMilli(row.optLong("at")).atOffset(ZoneOffset.ofHours(8))
        .format(DateTimeFormatter.ofPattern("MM/dd")) else ""
    val lilac=index%2==1
    var reporting by remember(row.id(),row.i("revision")){mutableStateOf(false)}
    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
        horizontalArrangement=Arrangement.spacedBy(8.dp)){
        Box(Modifier.size(36.dp).background(if(lilac)Color(0xFFEEE7FF) else Mint,CircleShape),
            contentAlignment=Alignment.Center){
            Text("匿",style=MaterialTheme.typography.titleSmall,color=if(lilac)Color(0xFF70519A) else Jade)
        }
        Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)){
            FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                Text("匿名同学",style=MaterialTheme.typography.titleSmall)
                if(date.isNotBlank())Text(date,color=Muted,style=MaterialTheme.typography.bodySmall)
            }
            FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                StarRow(row.i("stars").toDouble(),16.dp)
                if(row.optBoolean("selfReported"))Text("自报吃过",color=Muted,style=MaterialTheme.typography.labelSmall)
                if(row.s("comment").isBlank())Text("只评了星级",style=MaterialTheme.typography.labelSmall,color=Muted)
            }
        }
        if(row.optBoolean("canReport") && !reporting)
            OutlinedIconButton({reporting=true},Modifier.size(48.dp),enabled=!b.busy){
                Icon(Icons.Outlined.Flag,"举报",Modifier.size(18.dp),tint=Muted)
            }
    }
    if(row.s("comment").isNotBlank())Text(row.s("comment"),style=MaterialTheme.typography.bodyMedium)
    TagPills(row.strings("tags"))
    if(reporting && row.optBoolean("canReport"))ReportReview(b,row,{reporting=false}){
        reporting=false
        done()
    }
}

internal fun J.reviewEmptyLabel():String{
    val n=o("summary").i("count")
    return when{
        n==0 -> "还没有人评价"
        n==1 && optBoolean("mineVisible")->"目前只有你的评价"
        !optBoolean("preview") && optBoolean("hasText")->"没有其他人写下短评"
        else->"其他人暂时只评了星级"
    }
}

@Composable
internal fun ReviewPreview(b:Bites,id:String,place:Boolean=false,modifier:Modifier=Modifier,summary:J?=null,
                           readPreview:suspend (String,String)->J=b::reviewPreview){
    if(!validId(id))return
    val kind=if(place)"place" else "offer"
    val read=if(place)Route.PlaceReviews else Route.OfferReviews
    val write=if(place)Route.WritePlace else Route.WriteOffer
    val canWrite=!b.member || b.me.s("role")=="student"
    key(id,kind,b.epoch,b.me,b.cfg,b.target){
        var retry by remember{mutableIntStateOf(0)}
        var preview by remember(retry){mutableStateOf<J?>(null)}
        var failed by remember(retry){mutableStateOf(false)}
        LaunchedEffect(retry){
            try{preview=readPreview(kind,id)}
            catch(e:CancellationException){throw e}
            catch(_:Exception){failed=true}
        }
        val p=preview
        val source=p?.o("summary")?:summary
        val row=p?.rows()?.firstOrNull()
        val total=(source?.opt("count") as? Int)?.takeIf{it>=0}
        val all=if(total!=null)"全部 $total 条" else "全部评价"
        @Composable fun Comments(){
            when{
                failed->FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    Text("评价暂时没读到",Modifier.align(Alignment.CenterVertically),style=MaterialTheme.typography.bodySmall,color=Muted)
                    Secondary("重试",enabled=!b.busy){retry++}
                }
                p==null->ReviewLoading()
                row==null->Text(p.reviewEmptyLabel(),color=Muted,style=MaterialTheme.typography.bodyMedium)
                else->AnonymousReview(b,row,0){retry++}
            }
        }
        if(place){
            Column(modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(8.dp)){
                if(source!=null)RatingEntry(b,source,id,place=true)
                if(p!=null){
                    Column(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(12.dp)).padding(10.dp),
                        verticalArrangement=Arrangement.spacedBy(4.dp)){Comments()}
                }
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp),
                    verticalAlignment=Alignment.CenterVertically){
                    Secondary("看店评",Modifier.weight(1f).semantics{contentDescription="看店评 · $all"},!b.busy){b.open(Target(read,J(),id))}
                    if(canWrite)Primary("评店铺",Modifier.weight(1f),!b.busy){b.open(Target(write,J(),id))}
                }
                if(p==null)Comments()
            }
        }else ReviewCard(modifier){
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                Text("这道菜的口碑",Modifier.weight(1f).semantics{heading()},fontSize=18.sp,fontWeight=FontWeight.Bold)
                ReviewAction(all,!b.busy){b.open(Target(read,J(),id))}
            }
            if(source!=null)RatingEntry(b,source,id)
            Comments()
            if(canWrite)ReviewAction("写菜品评价",!b.busy,Modifier.fillMaxWidth(),edit=true){b.open(Target(write,J(),id))}
        }
    }
}

internal fun sameReviewedDish(target:J,row:J):Boolean =
    validId(target.id()) && validId(target.s("placeId")) &&
        listOf("id","campus","placeId","name","spec").all{target.s(it)==row.s(it)}

@Composable
private fun ReviewSubject(b:Bites,target:J){
    val dish=target.s("kind")=="offer"
    val config=b.cfg
    val scope=b.f
    val enabled=dish && config.o("flags").optBoolean("showImages") && config.s("imageMode")!="none"
    val existing=if(!dish)null else (b.stack.mapNotNull{it.item}+b.rank.rows()+b.menu).firstOrNull{
        sameReviewedDish(target,it)
    }
    // Sign-in can change the top picks and remove the original subject.
    // Look up only that public offer, never carry a guest photo over sign-in.
    val offer=key(b.epoch,b.me,target.id(),config,scope,existing){
        var restored by remember{mutableStateOf<J?>(null)}
        LaunchedEffect(enabled){
            if(enabled && existing==null && validId(target.id()) && scope.campus==target.s("campus")){
                try {
                    val row=kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO){
                        readItem(config,scope,target.id())
                    }
                    if(sameReviewedDish(target,row))restored=row
                }catch(e:CancellationException){throw e}
                catch(_:Exception){restored=null}
            }
        }
        existing ?: restored
    }
    val photo=if(enabled)offer?.authorizedPhoto(photoTime(offer.optJSONObject("media"))) else null
    val synthetic=target.s(if(dish)"place" else "name").endsWith("·演示") || offer?.isDemoDish()==true
    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)){
        Box(Modifier.size(56.dp).clip(RoundedCornerShape(14.dp)).background(Mint),contentAlignment=Alignment.Center){
            if(photo!=null)CloudPhoto(photo,Modifier.fillMaxSize())
            else Icon(if(dish)Icons.Outlined.Restaurant else Icons.Outlined.Storefront,null,Modifier.size(28.dp),tint=Jade)
        }
        Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)){
            Text(target.s("campus")+" · "+target.s("name"),style=MaterialTheme.typography.titleMedium)
            if(dish)Text(listOf(target.s("place").placeText(),target.s("stall").ifBlank{"窗口待核实"},
                target.s("spec").ifBlank{"规格待核实"}).joinToString(" · "),style=MaterialTheme.typography.bodySmall,color=Muted)
            else Text("出餐、环境及服务",style=MaterialTheme.typography.bodySmall,color=Muted)
            target.s("branchHint").takeIf{it.isNotBlank()}?.let{Text(it,style=MaterialTheme.typography.bodySmall,color=Muted)}
            if(synthetic)DemoBadge()
        }
    }
}

private fun J.canStartReview()=s("status").isBlank() || s("status")=="withdrawn" || optBoolean("canEdit")

// Return directly to the corresponding public list. A detour through detail can
// start a competing refresh and leave the editor on the back stack.
internal fun Bites.finishReview(writer:Target,owner:J,stamp:Int){
    if(target!==writer || gate!=Gate.App || me!==owner || epoch!=stamp || !member || busy)return
    val read=when(writer.route){
        Route.WriteOffer->Route.OfferReviews
        Route.WritePlace->Route.PlaceReviews
        else->return
    }
    val previous=stack.getOrNull(stack.lastIndex-1)
    if(previous?.route==read && previous.id==writer.id)back()
    else {
        error=""
        stack=stack.dropLast(1)+writer.copy(route=read)
    }
}

@Composable
internal fun PublicReviews(b:Bites){
    val target=b.target
    val id=target.id
    val dish=b.route==Route.OfferReviews || b.route==Route.WriteOffer
    val editor=b.route==Route.WriteOffer || b.route==Route.WritePlace
    val write=if(dish)Route.WriteOffer else Route.WritePlace
    val kind=if(dish)"offer" else "place"
    val path=ROOT+kind+"/"+id
    val owner=b.me
    val stamp=b.epoch
    key(target,stamp,owner){
        var sort by remember{mutableStateOf(target.item?.s("reviewSort")?.takeIf{it in listOf("low","recent","related")} ?: "recent")}
        var hasText by remember{mutableStateOf(target.item?.optBoolean("reviewText")==true)}
        var page by remember{mutableStateOf<J?>(null)}
        var notice by remember{mutableStateOf("")}
        var continuing by remember{mutableStateOf(false)}
        val scroll=b.scroll()
        fun load(order:String=sort,onlyText:Boolean=hasText,more:Boolean=false,after:String="",restore:Int=1){
            if(b.busy)return
            val old=if(more)page else null
            val url=reviewListPath(kind,id,order,onlyText,old)
            continuing=more
            if(!more)page=null
            notice=after
            sort=order
            hasText=onlyText
            if(!editor)target.item?.put("reviewSort",order)?.put("reviewText",onlyText)
            b.reviews(url){response->
                if(b.target===target && b.epoch==stamp && b.me===owner){
                    val current=b.reviewReadBack(checkedReviewFilter(response,order,onlyText,old),id,kind,old)
                    continuing=false
                    page=current
                    if(!editor){
                        val loaded=if(more)(target.item?.i("reviewPages") ?: 0)+1 else 1
                        target.item?.put("reviewPages",loaded)
                        if(restore>1 && current.s("next").isNotBlank())load(more=true,restore=restore-1)
                    }
                }
            }
        }
        // Store only the list controls on the in-memory route. After an auth
        // detour, re-read through the previous page before reattaching scroll.
        LaunchedEffect(target){load(restore=if(editor)1 else target.item?.i("reviewPages") ?: 1)}
        LaunchedEffect(continuing,b.busy,b.error){
            if(continuing && !b.busy && b.error.isNotBlank()){page=null;continuing=false}
        }
        val p=page.takeUnless{continuing && b.busy}
        val mine=p?.o("mine")
        val canContribute=!b.member || b.me.s("role")=="student"
        fun writeReview(){b.open(target.copy(route=write))}
        fun afterWrite()=b.finishReview(target,owner,stamp)
        Column(Modifier.fillMaxSize()){
            Box(Modifier.fillMaxWidth().padding(horizontal=16.dp)){
                PlanBar(if(editor)"写评价" else if(dish)"菜品口碑" else "店铺口碑",{b.back()}){
                    if(!editor && canContribute && mine!=null && mine.canStartReview()){
                        ReviewAction(if(mine.optBoolean("canEdit") && mine.s("status")!="withdrawn")"修改评价" else "写评价",
                            enabled=!b.busy && !b.reviewNeedsRefresh,edit=true,action=::writeReview,
                            modifier=if(b.member)Modifier else Modifier.semantics{contentDescription="游客，登录后写评价"})
                    }
                }
            }
            if(p==null){
                Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(16.dp)){
                    ReviewCard{
                        if(b.busy)ReviewLoading()
                        else Text("评价暂时没读到",style=MaterialTheme.typography.titleMedium)
                        Secondary("刷新评价",enabled=!b.busy){load()}
                    }
                }
                return@Column
            }
            val subject=p.o("target")
            Column(Modifier.fillMaxWidth().verticalScroll(scroll).padding(16.dp,8.dp),
                verticalArrangement=Arrangement.spacedBy(12.dp)){
                if(notice.isNotBlank())Text(notice,color=Jade)
                if(b.reviewNeedsRefresh && !b.busy)Text("旧稿已暂停，请先刷新评价。",color=Muted)
                ReviewCard{
                    ReviewSubject(b,subject)
                    HorizontalDivider()
                    if(!editor)Summary(p.o("summary"))
                    else {
                        if(b.member && canContribute && p.o("mine").canStartReview()){
                            key(p){
                                RatingEditor(b,p.o("mine"),p.strings("tags"),target.item?.s("meal").orEmpty(),{b.back()}){payload->
                                    b.reviews(path,payload,"PUT"){afterWrite()}
                                }
                            }
                        }else{
                            Text("当前无法修改这条评价",style=MaterialTheme.typography.bodyMedium)
                            Secondary("查看口碑",enabled=!b.busy){afterWrite()}
                        }
                    }
                }
                if(!editor){
                    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                        Text("大家怎么说",Modifier.weight(1f).semantics{heading()},fontSize=18.sp,fontWeight=FontWeight.Bold)
                        if(dish)ReviewAction("看店铺评价",!b.busy){
                            b.open(Target(Route.PlaceReviews,obj("fromOffer" to id),subject.s("placeId")))
                        }else {
                            val previous=b.stack.dropLast(1).lastOrNull()
                            if(previous?.route==Route.OfferReviews && previous.id==target.item?.s("fromOffer"))
                                ReviewAction("看菜品评价",!b.busy){b.back()}
                        }
                    }
                    FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                        for((order,label) in listOf("recent" to "近期","text" to "有文字","low" to "低分","related" to "相关")){
                            val filter=order=="text"
                            FilterChip(selected=if(filter)hasText else sort==order,enabled=!b.busy,
                                shape=RoundedCornerShape(14.dp),
                                colors=FilterChipDefaults.filterChipColors(selectedContainerColor=Jade,selectedLabelColor=Color.White),
                                onClick={if(filter)load(onlyText=!hasText) else load(order)},label={Text(label)})
                        }
                    }
                    val rows=p.rows().filterNot{it.optBoolean("mine") || it.id()==p.o("mine").id()}
                    ReviewCard{
                        if(hasText)Text("只看文字，评分统计包含全部公开评价。",style=MaterialTheme.typography.bodySmall,color=Muted)
                        if(rows.isEmpty() && p.s("next").isBlank()){
                            if(p.o("summary").i("count")>0)Text(p.reviewEmptyLabel(),style=MaterialTheme.typography.bodyMedium)
                            else Text("可以写下你的第一条短评。",style=MaterialTheme.typography.bodySmall,color=Muted)
                            if(hasText)Secondary("清除筛选",enabled=!b.busy){load(onlyText=false)}
                        }
                        rows.forEachIndexed{index,row->
                            key(row.id()){
                                if(index>0)HorizontalDivider()
                                AnonymousReview(b,row,index){load(after="已提交举报")}
                            }
                        }
                        if(p.s("next").isNotBlank())Secondary("加载更多评价",enabled=!b.busy){load(more=true)}
                    }
                    if(canContribute && mine!=null && mine.s("status").isNotBlank()){
                        ReviewCard{MyReview(b,p,path){load()}}
                    }
                }
                Secondary("刷新评价",enabled=!b.busy){if(editor)afterWrite() else load()}
                Spacer(Modifier.height(12.dp))
            }
        }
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
                OutlinedButton({load()},enabled=!b.busy){Text("刷新评价")}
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
                    OutlinedButton({b.open(Target(if(offer)Route.OfferReviews else Route.PlaceReviews,J(),target.id()))},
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
                OutlinedButton({load()},enabled=!b.busy){Text("刷新评价")}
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
                target.s("branchHint").takeIf{it.isNotBlank()}?.let{
                    Text(it,color=Muted,style=MaterialTheme.typography.bodySmall)
                }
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
