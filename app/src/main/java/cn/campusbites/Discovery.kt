@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package cn.campusbites

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material.icons.automirrored.outlined.ViewList
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import java.math.BigDecimal
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/** Scope is one Bites session. No saveable state or retained menu response. */
class DiscoveryState {
    val list = LazyListState()
    var term by mutableStateOf("")
    var nearby by mutableStateOf(false)
    var photos by mutableStateOf(false)
    var onlyImages by mutableStateOf(false)
    var onlyActive by mutableStateOf(false)
    var delivery by mutableStateOf(false)
    var price by mutableStateOf<Int?>(null)
    var sort by mutableStateOf("")
    var category by mutableStateOf("")
    var place by mutableStateOf("")
    var section by mutableStateOf("")
    var left by mutableStateOf("")
    var leftName by mutableStateOf("")

    fun reset() {
        term=""; onlyImages=false; onlyActive=false; delivery=false
        price=null; sort=""; category=""; place=""; section=""
    }

    fun first(x:J?) {
        left=x?.id().orEmpty()
        leftName=x?.s("name").orEmpty()
    }
}

private fun J.authorizedPhoto()=optJSONObject("media")?.takeIf {
    it.s("url").startsWith("/v2/media/"+id()+"/") && CloudApi.photoRef(it)!=null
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

private fun results(b:Bites,d:DiscoveryState):List<J>{
    val q=d.term.trim()
    val search=listOf(q,b.cfg.o("synonyms").s(q)).filter{it.isNotBlank()}
    val fields=b.cfg.strings("searchFields")
    val available=b.menu.filter { x ->
        (x.s("kind")=="周边")==d.nearby &&
            (!d.delivery || x.s("delivery").isNotBlank()) &&
            (!d.onlyImages || x.authorizedPhoto()!=null) &&
            (!d.onlyActive || x.active(b)) &&
            (d.category.isEmpty() || d.category==x.s("category")) &&
            (d.place.isEmpty() || d.place==x.s("place")) &&
            (d.price==null || !x.isNull("priceCents") && x.i("priceCents")<=d.price!!*100) &&
            (q.isEmpty() || fields.any{field->
                val values=when(field){
                    "菜名"->listOf(x.s("name"))
                    "别名"->x.strings("aliases")
                    "地点"->listOf(x.s("place"),x.s("floor"),x.s("audience"))
                    "窗口"->listOf(x.s("stall"))
                    "类别"->listOf(x.s("category"))+x.strings("tags")
                    else->emptyList()
                }
                values.any{value -> search.any{value.contains(it,ignoreCase=true)}}
            })
    }
    val amount=compareBy<J>{it.isNull("priceCents")}
    return when(d.sort){
        "价格升序"->available.sortedWith(amount.thenBy{it.i("priceCents")})
        "价格降序"->available.sortedWith(amount.thenByDescending{it.i("priceCents")})
        "核实时间"->available.sortedByDescending{it.optLong("verifiedAt")}
        else->available
    }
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
private fun Toggle(text:String, selected:Boolean=false, enabled:Boolean=true, action:()->Unit){
    val shape=RoundedCornerShape(12.dp)
    Box(Modifier.heightIn(min=48.dp).widthIn(min=48.dp).clickable(enabled=enabled,onClick=action),
        contentAlignment=Alignment.Center){
        Text(text,Modifier.background(if(selected) Mint else Color(0xfff3f6f5),shape)
            .padding(vertical=8.dp,horizontal=12.dp),
            color=if(selected) Jade else Muted,style=MaterialTheme.typography.labelLarge)
    }
}

@Composable
private fun DirectoryList(b:Bites) {
    val d=b.discovery
    val matches=remember(b.menu,d.term,d.nearby,d.category,d.place,d.sort,d.delivery,d.price,
        d.onlyActive,d.onlyImages,b.cfg){results(b,d)}
    LazyColumn(Modifier.fillMaxSize(),state=d.list,contentPadding=PaddingValues(horizontal=18.dp,vertical=6.dp)){
        item("toolbar"){
            FlowRow(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.Center){
                Text("发现",Modifier.heightIn(min=48.dp).padding(end=12.dp,top=8.dp).semantics{heading()},
                    style=MaterialTheme.typography.headlineMedium)
                TextButton({d.section=if(d.section=="校区")"" else "校区"},enabled=!b.busy){
                    Text(b.f.campus+"校区")
                    Icon(Icons.Outlined.ExpandMore,null,Modifier.size(18.dp))
                }
                TextButton({d.photos=!d.photos}){
                    Icon(if(d.photos)Icons.AutoMirrored.Outlined.ViewList else Icons.Outlined.Image,null,Modifier.size(18.dp))
                    Text(if(d.photos)"列表" else "图文")
                }

            }
            if(d.section=="校区")FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                b.cfg.strings("campuses").filter{it!=b.f.campus}.forEach{campus->
                    Toggle(campus+"校区",enabled=!b.busy) {
                        d.section=""
                        b.change(b.f.copy(campus=campus,place=null,seen=emptySet(),skipped=emptyList(),
                            action="rank",previous=""))
                    }
                }
            }
            val focus=LocalFocusManager.current
            OutlinedTextField(d.term,{ d.term=it.take(80) },singleLine=true,
                modifier=Modifier.fillMaxWidth(),shape=RoundedCornerShape(16.dp),
                textStyle=MaterialTheme.typography.bodyLarge,
                leadingIcon={ Icon(Icons.Outlined.Search,null,Modifier.size(21.dp)) },
                placeholder={ Text("搜菜名、地点或窗口") },
                trailingIcon=if(d.term.isEmpty()) null else ({
                    IconButton({d.term=""}){Icon(Icons.Outlined.Close,"清空搜索")}
                }),keyboardOptions=KeyboardOptions(imeAction=ImeAction.Search),
                keyboardActions=KeyboardActions(onSearch={focus.clearFocus()}))
            FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp),modifier=Modifier.padding(top=8.dp)){
                Toggle("校内食堂",!d.nearby){if(d.nearby){d.reset();d.nearby=false}}
                Toggle("周边商家",d.nearby){if(!d.nearby){d.reset();d.nearby=true}}
                if(d.nearby) Toggle("外卖线索",d.delivery){d.delivery=!d.delivery}
                else Toggle("本餐供应",d.onlyActive){d.onlyActive=!d.onlyActive}
            }
            FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                fun expand(name:String){ d.section=if(d.section==name)"" else name }
                Toggle(d.price?.let{"$it"+"元内"}?:"价格",d.price!=null){expand("价格")}
                Toggle(d.sort.ifBlank {b.cfg.strings("sorts").firstOrNull().orEmpty()},d.sort.isNotBlank()){expand("排序")}
                Toggle("筛选",d.place!="" || d.category!="" || d.onlyImages){expand("筛选")}
                if(d.term!="" || d.price!=null || d.place!="" || d.category!="" || d.onlyImages || d.onlyActive || d.delivery)
                    TextButton(d::reset){Text("清空条件")}
            }
            when(d.section){
                "价格" -> FlowRow(horizontalArrangement=Arrangement.spacedBy(5.dp)){
                    Toggle("不限",d.price==null){d.price=null;d.section=""}
                    b.cfg.strings("budgets").mapNotNull{it.toIntOrNull()}.forEach{v->
                        Toggle(v.toString()+"元内",d.price==v){d.price=v;d.section=""}
                    }
                }
                "排序" -> FlowRow(horizontalArrangement=Arrangement.spacedBy(5.dp)){
                    b.cfg.strings("sorts").forEach { label ->
                        Toggle(label,d.sort==label){d.sort=label;d.section=""}
                    }
                }
                "筛选" -> {
                    Toggle("只看有图",d.onlyImages){d.onlyImages=!d.onlyImages}
                    FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                        b.cfg.strings("categories").forEach { category ->
                            Toggle(category,d.category==category){d.category=if(d.category==category)"" else category}
                        }
                    }
                    Column(Modifier.heightIn(max=190.dp).verticalScroll(rememberScrollState())){
                        val places=b.menu.filter{(it.s("kind")=="周边")==d.nearby}.map{it.s("place")}.distinct()
                        places.forEach { label ->
                            TextButton({d.place=if(d.place==label)"" else label;d.section=""}){
                                Text(if(d.place==label)"✓ $label" else label)
                            }
                        }
                    }
                    TextButton({d.section=""}){Text("收起筛选")}
                }
            }
            if(d.left.isNotBlank()){
                Row(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(12.dp)).padding(horizontal=12.dp),
                    verticalAlignment=Alignment.CenterVertically){
                    Text("待对比 · "+d.leftName,Modifier.weight(1f),color=Jade)
                    TextButton({d.first(null)}){Text("取消对比")}
                }
            }
            val hint=if(d.delivery) {
                "全校 "+b.cfg.i("deliveryPlaces")+" 处 · 本校区 "+
                    b.menu.filter{it.s("delivery").isNotBlank()}.map{it.s("place")}.distinct().size+" 处"
            } else b.f.period+" · "+matches.size+" 道 · 参考价以现场为准"
            Text(hint,Modifier.padding(vertical=8.dp),color=Muted,style=MaterialTheme.typography.bodySmall)
            if(d.delivery)Text("旧资料仅提供线索，配送范围请向商家核实。",color=Muted,style=MaterialTheme.typography.bodySmall)
            if(matches.isEmpty())Text("没有符合条件的菜品",Modifier.padding(vertical=24.dp),color=Ink)
        }
        items(matches,key={it.id()}) { item ->
            val image=item.authorizedPhoto()
            HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
            Row(Modifier.fillMaxWidth().heightIn(min=56.dp)
                .clickable(enabled=!b.busy){b.go(Route.Detail,item)}.padding(vertical=12.dp),
                verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)){
                if(d.photos && image!=null)CloudPhoto(image,Modifier.size(86.dp))
                Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(4.dp)){
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(6.dp)){
                        Text(item.s("name"),Modifier.weight(1f),style=MaterialTheme.typography.titleMedium)
                        Text(item.money(),color=if(item.isNull("priceCents"))Muted else Color(0xff9c4018),
                            style=MaterialTheme.typography.titleSmall)
                    }
                    Text(listOf(item.location(),item.s("spec").ifBlank{"规格不详"}).joinToString(" · "),
                        style=MaterialTheme.typography.bodySmall,color=Muted)
                    Text(item.sourceStamp(b),style=MaterialTheme.typography.bodySmall,
                        color=if(item.active(b)) Jade else Muted)
                    if(d.photos && image==null) Text("暂无可用图片",color=Muted,style=MaterialTheme.typography.labelSmall)
                    if(!d.photos && image!=null)Text(image.s("kind"),style=MaterialTheme.typography.labelSmall,color=Jade)
                }
            }
        }
    }
}


@Composable
private fun OfferFacts(b:Bites,x:J,compact:Boolean){
    val picture=x.authorizedPhoto()
    val ctx=LocalContext.current
    if(picture!=null) CloudPhoto(picture,Modifier.fillMaxWidth().aspectRatio(if(compact)1.3f else 2.15f))
    Text(x.s("name"),style=if(compact)MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleLarge)
    Text((if(!x.active(b) && !x.isNull("priceCents"))"参考价 " else "")+x.money()+" · "+x.s("spec").ifEmpty{"规格不详"},color=Color(0xff9c4018),fontWeight=FontWeight.SemiBold)
    Text(x.location(),style=MaterialTheme.typography.bodyMedium)
    Text(x.sourceStamp(b),color=if(x.active(b))Jade else Muted,style=MaterialTheme.typography.bodySmall)
    if(!x.active(b))Text("尚未核实为本餐供应",color=Muted,style=MaterialTheme.typography.bodySmall)
    if(!compact){
        val until=x.optLong(if(x.active(b))"expiresAt" else "lastExpiresAt")
        if(until>0)Text((if(x.active(b))"价格与供应有效至 " else "上次有效期至 ")+stampTime(until,b.cfg,true),
            color=Muted,style=MaterialTheme.typography.bodySmall)
        if(x.s("supplySource").isNotEmpty())
            Text("供应依据 · "+x.s("supplySource"),color=Muted,style=MaterialTheme.typography.bodySmall)
        if(!x.isNull("referencePriceCents") && x.active(b) && x.i("referencePriceCents")!=x.i("priceCents"))
            Text("资料参考价 "+obj("priceCents" to x.i("referencePriceCents")).money(),color=Muted,style=MaterialTheme.typography.bodySmall)
    }
    val tags=x.strings("tags")
    val reasons=b.rank.rows().firstOrNull{it.id()==x.id()}?.strings("reasons").orEmpty()
    Text(if(tags.isEmpty())"口味待核实" else tags.joinToString(" · "),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(reasons.isNotEmpty())Text(reasons.joinToString(" · "),color=Jade,style=MaterialTheme.typography.bodySmall)
    if(x.s("audience").isNotBlank())Text(x.s("audience"),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(x.s("delivery").isNotBlank())Text(x.s("delivery"),color=Muted,style=MaterialTheme.typography.bodySmall)
    Text("来源 · "+x.s("source"),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(picture!=null)Text(picture.s("kind")+" · "+picture.s("author")+" · "+picture.s("license"),
        color=Muted,style=MaterialTheme.typography.bodySmall)
    TextButton({
        ctx.getSystemService(ClipboardManager::class.java)?.setPrimaryClip(ClipData.newPlainText("菜名",x.s("name")))
        b.message="已复制菜名"
    }){Text("复制菜名")}
}

@Composable
private fun Details(b:Bites,x:J){
    val d=b.discovery
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal=18.dp,vertical=8.dp),
        verticalArrangement=Arrangement.spacedBy(8.dp)){
        Text("详情",Modifier.semantics{heading()},style=MaterialTheme.typography.headlineMedium)
        OfferFacts(b,x,false)
        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
            Secondary(if(x.id() in b.me.strings("favorites"))"已收藏" else "收藏",enabled=!b.busy){b.go(Route.Favorite,x)}
            Secondary(if(x.id() in b.me.strings("blocked"))"已避雷" else "避雷",enabled=!b.busy){b.go(Route.Block,x)}
            Secondary("纠错",enabled=!b.busy){b.go(Route.Correction,x)}
        }
        if(x.active(b)){
            Primary("就吃这个",Modifier.fillMaxWidth(),!b.busy){b.choose(x)}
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
        val picture=x.authorizedPhoto()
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
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal=16.dp,vertical=8.dp),
        verticalArrangement=Arrangement.spacedBy(12.dp)){
        Text("菜品对比",Modifier.semantics{heading()},style=MaterialTheme.typography.headlineMedium)
        Text(explanation,Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(12.dp)).padding(12.dp),color=Jade)
        BoxWithConstraints(Modifier.fillMaxWidth()){
            val sideBySide=maxWidth>=340.dp && androidx.compose.ui.platform.LocalDensity.current.fontScale<=1.35f
            val width=if(sideBySide)(maxWidth-12.dp)/2 else maxWidth
            FlowRow(horizontalArrangement=Arrangement.spacedBy(12.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
                pair.forEach{x->
                    Column(Modifier.width(width).background(MaterialTheme.colorScheme.surfaceVariant,RoundedCornerShape(16.dp))
                        .padding(12.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
                        OfferFacts(b,x,true)
                        if(x.active(b))Secondary("选这道",enabled=!b.busy){ b.choose(x) }
                    }
                }
            }
        }
        Text("复制菜名仅供自行搜索，不代表已购买或吃过。",style=MaterialTheme.typography.bodySmall,color=Muted)
        Secondary("结束对比",Modifier.fillMaxWidth(),!b.busy){
            b.discovery.first(null)
            b.back()
            if(b.route==Route.Detail)b.back()
        }
    }
}
