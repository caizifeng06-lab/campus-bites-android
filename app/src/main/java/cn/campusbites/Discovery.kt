@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package cn.campusbites

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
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

internal fun J.active(b:Bites)=optString("supplyState","verified")=="verified" && s("status")=="供应" && s("period")==b.f.period &&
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

private fun J.sourceStamp(b:Bites):String {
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
    if(picture!=null) CloudPhoto(picture,Modifier.fillMaxWidth().aspectRatio(if(compact)1.3f else 2.15f))
    else Box(Modifier.fillMaxWidth().height(if(compact)46.dp else 72.dp)
        .background(MaterialTheme.colorScheme.surfaceVariant,RoundedCornerShape(12.dp)),
        contentAlignment=androidx.compose.ui.Alignment.Center){
        Text(x.s("category").ifBlank{"菜品"}+" · 暂无可用图片",style=MaterialTheme.typography.bodySmall,color=Muted)
    }
    Text(x.s("name"),style=if(compact)MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleLarge)
    Text((if(!x.active(b) && !x.isNull("priceCents"))"参考价 " else "")+x.money()+" · "+x.s("spec").ifEmpty{"规格不详"},color=Color(0xff9c4018),fontWeight=FontWeight.SemiBold)
    Text(x.location(),style=MaterialTheme.typography.bodyMedium)
    OfferRatings(x)
    Text(x.sourceStamp(b),color=if(x.active(b))Jade else Muted,style=MaterialTheme.typography.bodySmall)
    if(!x.active(b))Text("尚未核实为本餐供应",color=Muted,style=MaterialTheme.typography.bodySmall)
    if(!compact){
        val until=x.optLong(if(x.active(b))"expiresAt" else "lastExpiresAt")
        if(until>0)Text((if(x.active(b))"价格与供应有效至 " else "上次有效期至 ")+stampTime(until,b.cfg,true),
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
        if(x.s("supplySource").isNotEmpty())
            Text("供应依据 · "+x.s("supplySource").originText(),color=Muted,style=MaterialTheme.typography.bodySmall)
        if(!x.isNull("referencePriceCents") && x.active(b) && x.i("referencePriceCents")!=x.i("priceCents"))
            Text("资料参考价 "+obj("priceCents" to x.i("referencePriceCents")).money(),color=Muted,style=MaterialTheme.typography.bodySmall)
    }
    val tags=x.strings("tags")
    val reasons=b.rank.rows().firstOrNull{it.id()==x.id()}?.strings("reasons").orEmpty()
    Text(if(tags.isEmpty())"口味待核实" else tags.joinToString(" · "),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(x.active(b) && x.has("matches")){
        val prefix=if(x.optBoolean("matches"))"符合条件 · " else "不符合本餐 · "
        Text(prefix+x.s("matchReason"),color=Jade,style=MaterialTheme.typography.bodySmall)
    }else if(reasons.isNotEmpty())Text(reasons.joinToString(" · "),color=Jade,style=MaterialTheme.typography.bodySmall)
    if(x.s("audience").isNotBlank())Text(x.s("audience"),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(x.s("delivery").isNotBlank())Text(x.s("delivery"),color=Muted,style=MaterialTheme.typography.bodySmall)
    Text("来源 · "+x.s("source").originText(),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(picture!=null)Text(picture.s("kind")+" · "+picture.s("author")+" · "+picture.s("license"),
        color=Muted,style=MaterialTheme.typography.bodySmall)
    TextButton({
        b.message=try{
            val clipboard=ctx.getSystemService(ClipboardManager::class.java)
            if(clipboard==null)"无法访问剪贴板，请稍后重试"
            else{
                clipboard.setPrimaryClip(ClipData.newPlainText("菜名",x.s("name")))
                "已复制菜名"
            }
        }catch(_:SecurityException){"系统未允许复制"}
    }){Text("复制菜名")}
    if(!compact)Text("仅供自行搜索，不保证有同款，不会下单、支付或记餐。",
        style=MaterialTheme.typography.bodySmall,color=Muted)
}

@Composable
private fun Details(b:Bites,x:J){
    if(b.member)HeatVisit(b,x)
    val d=b.discovery
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal=18.dp,vertical=8.dp),
        verticalArrangement=Arrangement.spacedBy(8.dp)){
        Text("详情",Modifier.semantics{heading()},style=MaterialTheme.typography.headlineMedium)
        OfferFacts(b,x,false)
        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
            Secondary(if(x.id() in b.me.strings("favorites"))"已收藏" else "收藏",enabled=!b.busy){b.go(Route.Favorite,x)}
            Secondary(if(x.id() in b.me.strings("blocked"))"已避雷" else "避雷",enabled=!b.busy){b.go(Route.Block,x)}
            Secondary("纠错",enabled=!b.busy){b.go(Route.Correction,x)}
            Secondary("加入清单",enabled=!b.busy){b.go(Route.Lists,x)}
            Secondary("食堂热度",enabled=!b.busy){b.open(Target(Route.Heat,id=x.s("placeId")))}
            PlaceReviewLink(b,x.s("placeId"))
            OfferReviewLink(b,x.id())
        }
        if(x.active(b)){
            Primary("就吃这个",Modifier.fillMaxWidth(),!b.busy && x.optBoolean("matches",true)){b.choose(x)}
            Text("已核实不含 · "+x.strings("knownFree").joinToString("、").ifBlank{"暂无证据"},
                style=MaterialTheme.typography.bodySmall,color=Muted)
            Text(b.cfg.s("ingredientHint"),style=MaterialTheme.typography.bodySmall,color=Muted)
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
        val picture=x.authorizedPhoto(photoTime(x.optJSONObject("media")))
        if(picture!=null || x.s("url").startsWith("https://")){
            var expanded by remember { mutableStateOf(false) }
            TextButton({expanded=!expanded}){Text(if(expanded)"收起出处" else "查看出处与授权")}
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
                val location=if(pair[0].s("windowId").isNotBlank() && pair[0].s("windowId")==pair[1].s("windowId"))
                    "同一窗口" else if(pair.any{it.s("windowId").isBlank()})"窗口待核实" else "不同窗口"
                val price=if(cents==0L)"价格相同" else pair[if(cents<0)0 else 1].s("name")+" 更便宜"
                Text("$location · $price",style=MaterialTheme.typography.bodyMedium)
            }
            BoxWithConstraints(Modifier.fillMaxWidth()){
                val sideBySide=maxWidth>=340.dp && androidx.compose.ui.platform.LocalDensity.current.fontScale<=1.35f
                val width=if(sideBySide)(maxWidth-12.dp)/2 else maxWidth
                FlowRow(horizontalArrangement=Arrangement.spacedBy(12.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
                    pair.forEach{x->
                        Column(Modifier.width(width).background(MaterialTheme.colorScheme.surfaceVariant,RoundedCornerShape(16.dp))
                            .padding(12.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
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
