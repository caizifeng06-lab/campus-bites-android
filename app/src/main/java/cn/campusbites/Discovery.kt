@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package cn.campusbites

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.sp
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.math.BigDecimal
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

internal fun J.authorizedPhoto(now:Long=0)=optJSONObject("media")?.takeIf {
    it.s("url").startsWith("/v2/media/"+id()+"/") && CloudApi.photoRef(it,now=now)!=null
}

internal fun J.active(b:Bites)=selectableSupply(legacy=true) && s("status")=="供应" && s("period")==b.f.period &&
    s("checked")==b.f.day && optLong("expiresAt")>b.cfg.optLong("server_time") && !isNull("priceCents")

internal fun J.supplyNote()=when(s("supplyState")){
    "conflict"->"核实信息冲突 · 待核实"
    "expired"->"已过期 · 待核实"
    "closed","unavailable"->s("status")
    else->"本餐待核实"
}

internal fun stampTime(seconds:Long,cfg:J,days:Boolean=false):String =
    Instant.ofEpochSecond(seconds).atOffset(ZoneOffset.ofTotalSeconds(cfg.i("utcOffset")*60))
        .format(DateTimeFormatter.ofPattern(if(days)"MM-dd HH:mm" else "HH:mm"))

internal fun compareLocation(a:J,b:J):String = when {
    a.s("windowId").isNotBlank() && b.s("windowId").isNotBlank() ->
        if(a.s("windowId")==b.s("windowId")) "同一窗口" else "不同窗口"
    a.s("placeId").isNotBlank() && b.s("placeId").isNotBlank() ->
        if(a.s("placeId")==b.s("placeId")) "同一餐厅" else "不同餐厅"
    else -> ""
}

internal fun J.sourceStamp(b:Bites):String {
    if(isCourseQuote())return s("period")+" · "+s("supplySource")
    val verified=if(active(b)) {
        val stamp=Instant.ofEpochSecond(getLong("verifiedAt"))
            .atOffset(ZoneOffset.ofTotalSeconds(b.cfg.i("utcOffset")*60))
            .format(DateTimeFormatter.ofPattern("HH:mm"))
        s("period")+" "+stamp+" 核实"
    } else supplyNote()+" · 参考资料"
    return listOf(verified,s("date")).filter(String::isNotBlank).joinToString(" · ")
}

@Composable
fun Discovery(b:Bites) {
    when(b.route){
        Route.Discover -> DirectoryList(b)
        Route.Detail -> b.target.item?.let { Details(b,it) }
        Route.Compare -> ComparePage(b)
        else -> Unit
    }
}

@Composable
private fun OfferFacts(b:Bites,x:J,compact:Boolean){
    val picture=x.authorizedPhoto(photoTime(x.optJSONObject("media")))
    val ctx=LocalContext.current
    if(compact){
        if(picture!=null)CloudPhoto(picture,Modifier.fillMaxWidth().aspectRatio(1.3f))
        else Text(x.s("category").ifBlank{"菜品"},style=MaterialTheme.typography.bodySmall,color=Muted)
        Text(x.s("name"),style=MaterialTheme.typography.titleMedium)
        Text((if(!x.active(b) && !x.isNull("priceCents"))"参考价 " else "")+x.money()+" · "+x.s("spec").ifEmpty{"规格不详"},
            color=Jade,fontWeight=FontWeight.SemiBold)
        Text(x.location(),style=MaterialTheme.typography.bodyMedium)
        RatingEntry(b,x.optJSONObject("ratingSummary"),x.id(),compact=true)
    }
    RatingEntry(b,x.optJSONObject("placeRatingSummary"),x.s("placeId"),place=true,compact=true)
    if(!compact || !x.isCourseQuote())Text(x.sourceStamp(b),color=if(x.active(b))Jade else Muted,style=MaterialTheme.typography.bodySmall)
    if(!x.active(b))Text("尚未核实为本餐供应",color=Muted,style=MaterialTheme.typography.bodySmall)
    if(!compact){
        val until=x.optLong(if(x.active(b))"expiresAt" else "lastExpiresAt")
        if(until>0 && !x.isCourseQuote())Text((if(x.active(b))"价格与供应有效至 " else "上次有效期至 ")+stampTime(until,b.cfg,true),
            color=Muted,style=MaterialTheme.typography.bodySmall)
        if(x.s("status")=="售罄" && x.optLong("expiresAt")>0)
            Text("本餐售罄至 "+stampTime(x.optLong("expiresAt"),b.cfg),color=Muted,style=MaterialTheme.typography.bodySmall)
        if(x.s("ingredientState").isNotBlank()){
            val expiry=x.optLong("ingredientExpiresAt")
            val note=when{
                x.s("ingredientState")=="verified" && expiry>b.cfg.optLong("server_time")->
                    "配料核实有效至 "+stampTime(expiry,b.cfg,true)
                x.s("ingredientState")=="expired"->"配料证据已过期，当前成分未知"
                else->"配料未核实，不能确认不含忌口食材"
            }
            Text(note,color=Muted,style=MaterialTheme.typography.bodySmall)
        }
        if(x.s("supplySource").isNotEmpty() && !x.isCourseQuote())
            Text("供应依据 · "+x.s("supplySource").originText(),color=Muted,style=MaterialTheme.typography.bodySmall)
        if(!x.isNull("referencePriceCents") && x.active(b) && x.i("referencePriceCents")!=x.i("priceCents"))
            Text("资料参考价 "+obj("priceCents" to x.i("referencePriceCents")).money(),color=Muted,style=MaterialTheme.typography.bodySmall)
    }
    val tags=x.strings("tags")
    if(compact)Text(if(tags.isEmpty())"口味待核实" else tags.joinToString(" · "),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(x.active(b) && x.has("matches")){
        val prefix=if(x.optBoolean("matches"))"符合条件 · " else "不符合本餐 · "
        Text(prefix+x.s("matchReason"),color=Jade,style=MaterialTheme.typography.bodySmall)
    }
    if(x.s("audience").isNotBlank())Text(x.s("audience"),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(x.s("delivery").isNotBlank())Text(x.s("delivery"),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(x.s("source").isNotBlank())Text("来源 · "+x.s("source").originText(),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(picture!=null)Text(picture.s("kind")+" · "+picture.s("author")+" · "+picture.s("license"),
        color=Muted,style=MaterialTheme.typography.bodySmall)
    Secondary("复制菜名"){
        b.message=try{
            val clipboard=ctx.getSystemService(ClipboardManager::class.java)
            if(clipboard==null)"无法访问剪贴板，请稍后重试"
            else{
                clipboard.setPrimaryClip(ClipData.newPlainText("菜名",x.s("name")))
                "已复制菜名"
            }
        }catch(_:SecurityException){"系统未允许复制"}
    }
    if(!compact)Text("仅供自行搜索，不保证有同款，不会下单、支付或记餐。",
        style=MaterialTheme.typography.bodySmall,color=Muted)
}

@Composable
private fun Details(b:Bites,x:J){
    if(b.member)HeatVisit(b,x)
    val d=b.discovery
    val favorite=x.id() in b.me.strings("favorites")
    val picture=x.authorizedPhoto(photoTime(x.optJSONObject("media")))
    val active=x.active(b)
    val eligible=active && x.optBoolean("matches",true)
    val ranked=b.rank.rows().firstOrNull{it.id()==x.id() && it.i("revision")==x.i("revision") &&
        it.opt("priceCents")==x.opt("priceCents")}
    var more by remember(x){mutableStateOf(false)}
    @Composable fun Tools(){
        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
            Secondary(if(x.id() in b.me.strings("blocked"))"已避雷" else "避雷",enabled=!b.busy){b.go(Route.Block,x)}
            Secondary("纠错",enabled=!b.busy){b.go(Route.Correction,x)}
            Secondary("加入清单",enabled=!b.busy){b.go(Route.Lists,x)}
            Secondary("食堂热度",enabled=!b.busy){b.open(Target(Route.Heat,id=x.s("placeId")))}
            PlaceReviewLink(b,x.s("placeId"))
            if(b.undoId.isNotEmpty())Secondary("撤销修改",enabled=!b.busy && b.uncertain==null){b.undo()}
            if(!b.member)Secondary("退出",enabled=!b.busy){b.logout()}
            Secondary("刷新",enabled=!b.busy){b.refresh()}
        }
    }
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal=16.dp,vertical=4.dp),
        verticalArrangement=Arrangement.spacedBy(6.dp)){
        PlanBar("菜品详情",b::back){
            RoundAction(if(favorite)Icons.Filled.Favorite else Icons.Outlined.FavoriteBorder,
                if(favorite)"已收藏" else "收藏",!b.busy){b.go(Route.Favorite,x)}
        }
        PlanCard(Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)),padding=0.dp){
            if(picture!=null)CloudPhoto(picture,Modifier.fillMaxWidth().aspectRatio(1.9f))
            Column(Modifier.padding(14.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
                FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                    Text(x.s("name"),Modifier.semantics{heading()},fontSize=20.sp,lineHeight=28.sp,fontWeight=FontWeight.Bold)
                    val price=(if(!active && !x.isNull("priceCents"))"参考价 " else "")+x.mealPrice()
                    Text(price,color=Jade,fontSize=20.sp,lineHeight=28.sp,fontWeight=FontWeight.Bold)
                }
                FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp),verticalArrangement=Arrangement.spacedBy(4.dp)){
                    Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(4.dp)){
                        Icon(Icons.Outlined.Place,null,Modifier.size(16.dp),tint=Muted)
                        Text(x.location(),color=Muted,style=MaterialTheme.typography.bodySmall)
                    }
                    Text(x.s("spec").ifBlank{"规格不详"},Modifier.background(Oat,RoundedCornerShape(5.dp)).padding(horizontal=4.dp),
                        color=Muted,style=MaterialTheme.typography.bodySmall)
                }
                FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp),verticalArrangement=Arrangement.spacedBy(4.dp)){
                    val labels=x.strings("tags").ifEmpty{listOf("口味待核实")}+
                        listOfNotNull(if(picture==null)x.s("category").ifBlank{"菜品"}+" · 暂无可用图片" else null)
                    labels.distinct().forEach{
                        Text(it,Modifier.background(Mint,RoundedCornerShape(8.dp)).padding(horizontal=7.dp,vertical=4.dp),
                            color=Spice,style=MaterialTheme.typography.labelSmall)
                    }
                    if(x.isDemoDish())DemoBadge()
                    else x.s("supplySource").ifBlank{x.s("source")}.takeIf{it.isNotBlank()}?.let{
                        Text(it.originText(),Modifier.align(Alignment.CenterVertically),color=Muted,
                            style=MaterialTheme.typography.labelSmall)
                    }
                    if(active && !x.isCourseQuote())Text("已核实不含 · "+x.strings("knownFree").joinToString("、").ifBlank{"暂无证据"},
                        Modifier.align(Alignment.CenterVertically),style=MaterialTheme.typography.bodySmall,color=Muted)
                }
                when{
                    !active -> Text(x.supplyNote()+" · 尚未核实为本餐供应",color=Muted,style=MaterialTheme.typography.bodyMedium)
                    !eligible -> Text(x.s("matchReason").ifBlank{"不符合本餐条件"},color=Jade)
                    ranked!=null && b.cfg.o("flags").optBoolean("showReasons") -> ReasonLink(b,ranked){b.editMealFilters()}
                    x.s("matchReason").isNotBlank() -> Text(x.s("matchReason"),color=Jade,style=MaterialTheme.typography.bodyMedium)
                }
                FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(10.dp),
                    verticalArrangement=Arrangement.spacedBy(6.dp)){
                    if(active)Primary("就吃这个",Modifier.weight(1f).widthIn(min=144.dp),enabled=!b.busy && eligible){b.choose(x)}
                    Secondary(if(more)"收起" else "更多",enabled=!b.busy){more=!more}
                }
                if(more)Tools()
            }
        }
        Spacer(Modifier.height(1.dp))
        ReviewPreview(b,x.id(),summary=x.optJSONObject("ratingSummary"))
        if(!more)Tools()
        PlanCard(Modifier.fillMaxWidth()){
            Text("门店与供应信息",Modifier.semantics{heading()},style=MaterialTheme.typography.titleMedium)
            OfferFacts(b,x,false)
            if(active)Text(b.cfg.s("ingredientHint"),style=MaterialTheme.typography.bodySmall,color=Muted)
        }
        val label=when(d.left) { ""->"加入对比"; x.id()->"取消对比"; else->"查看对比" }
        Secondary(label,Modifier.fillMaxWidth(),!b.busy){
            when(d.left) {
                "" -> {
                    d.first(x)
                    if(b.tab==1)b.back() else b.go(Route.Discover)
                }
                x.id() -> d.first(null)
                else -> b.compare(obj("id" to d.left),x)
            }
        }
        PhotoContribution(b,x)
        if(picture!=null || x.s("url").startsWith("https://")){
            var expanded by remember { mutableStateOf(false) }
            Secondary(if(expanded)"收起出处" else "查看出处与授权"){expanded=!expanded}
            if(expanded) {
                if(picture!=null) {
                    val until=picture.optLong("validUntil")
                    Text("关联此窗口与规格 · 图片版本 "+picture.i("revision")+" · "+
                        if(until>0)"授权至 "+stampTime(until,b.cfg,true) else "许可未约定到期时间",
                        style=MaterialTheme.typography.bodySmall,color=Muted)
                    if(picture.s("kind")=="本店实拍")Text("用户自摄 · 仅授权食间展示",style=MaterialTheme.typography.bodySmall,color=Muted)
                }
                listOf(x.s("url"),picture?.s("source"),picture?.s("terms")).filterNotNull()
                    .filter{it.startsWith("https://")}.distinct().forEach{
                        Text(it,style=MaterialTheme.typography.bodySmall,color=Muted)
                    }
            }
        }
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun ComparePage(b:Bites){
    val pair=b.comparison.rows()
    if(pair.size!=2) return
    val cents=b.comparison.optLong("differenceCents")
    val explanation=when{
        pair.any{it.isNull("priceCents")} -> "价格待核实，暂不计算差价"
        pair.any{it.s("spec").isBlank()} -> "规格待核实，暂不计算差价"
        pair.first().s("spec")!=pair.last().s("spec")->"规格不同，暂不计算差价"
        pair.any{!it.active(b)} || b.comparison.isNull("differenceCents") -> "当餐供应待核实，暂不计算差价"
        else -> "同规格 · 差价 ¥"+BigDecimal.valueOf(cents,2).abs().stripTrailingZeros().toPlainString()
    }
    Column(Modifier.fillMaxSize().padding(horizontal=16.dp,vertical=8.dp),
        verticalArrangement=Arrangement.spacedBy(8.dp)){
        Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(b.scroll()),
            verticalArrangement=Arrangement.spacedBy(12.dp)){
            Text("菜品对比",Modifier.semantics{heading()},style=MaterialTheme.typography.headlineMedium)
            Text(explanation,Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(12.dp)).padding(12.dp),color=Jade)
            if(!b.comparison.isNull("differenceCents")){
                val location=compareLocation(pair[0],pair[1])
                val price=if(cents==0L)"价格相同" else pair[if(cents<0)0 else 1].s("name")+" 更便宜"
                Text(listOf(location,price).filter(String::isNotBlank).joinToString(" · "),style=MaterialTheme.typography.bodyMedium)
            }
            BoxWithConstraints(Modifier.fillMaxWidth()){
                val sideBySide=maxWidth>=340.dp && androidx.compose.ui.platform.LocalDensity.current.fontScale<=1.35f
                val width=if(sideBySide)(maxWidth-12.dp)/2 else maxWidth
                FlowRow(horizontalArrangement=Arrangement.spacedBy(12.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
                    pair.forEach{x->
                        PlanCard(Modifier.width(width),padding=12.dp){
                            OfferFacts(b,x,true)
                            if(x.active(b))Secondary("选这道",enabled=!b.busy && x.optBoolean("matches",true)){ b.choose(x) }
                        }
                    }
                }
            }
            Text("复制菜名仅供自行搜索，不代表已购买或吃过。",style=MaterialTheme.typography.bodySmall,color=Muted)
        }
        Secondary("结束对比",Modifier.fillMaxWidth(),!b.busy){
            b.discovery.first(null)
            b.back()
            if(b.route==Route.Detail)b.back()
        }
    }
}
