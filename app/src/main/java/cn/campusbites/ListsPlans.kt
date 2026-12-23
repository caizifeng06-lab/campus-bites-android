@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package cn.campusbites

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.UUID
import kotlinx.coroutines.flow.first

internal fun collectionCode(kind:String,input:String):String? =
    shareCode(kind,input)

internal fun moveEntry(rows:List<J>,from:Int,delta:Int):List<J> =
    rows.toMutableList().apply{add(from+delta,removeAt(from))}

internal fun collectionSelection(doc:J,plan:Boolean,picks:Set<Int>,notes:Set<Int>,days:Int):J =
    obj("id" to doc.id(),"baseRevision" to doc.i("revision"),"days" to days).apply{
        if(!plan){
            put("selected",A(picks.sorted()))
            put("notes",A(notes.intersect(picks).sorted()))
        }
    }

private fun J.withField(key:String,value:Any?):J=J(toString()).apply{
    put(key,when(value){null->J.NULL; is Collection<*> -> A(value); else -> value})
}
private fun listScope(s:MealScope)=s.request().apply{remove("action");remove("previous");remove("seen")}
private fun stamp(seconds:Long):String=if(seconds<=0L)"待核实" else
    Instant.ofEpochSecond(seconds).atOffset(ZoneOffset.ofHours(8)).format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm"))
private fun listPayload(doc:J)=obj("title" to doc.s("title").trim(),"campus" to doc.s("campus"),
    "entries" to doc.rows("entries").map{obj("id" to it.id(),"kind" to it.s("kind"),"note" to it.s("note"))})
private const val COPY_BOUNDARY="撤回后原链接失效，已经复制的内容仍由对方独立保留。"

private class Library(val b:Bites,val plan:Boolean) {
    val kind=if(plan)"plans" else "lists"
    val root="/v2/$kind"
    val noun=if(plan)"每日菜单" else "爱吃清单"
    var screen by mutableStateOf("index")
    var index by mutableStateOf(J())
    var doc by mutableStateOf(J())
    var token by mutableStateOf("")
    var request by mutableStateOf(J())
    var preview by mutableStateOf(J())
    var options by mutableStateOf(J())
    var query by mutableStateOf("")
    var favorite by mutableStateOf(false)
    var target by mutableStateOf("")
    var message by mutableStateOf("")
    var showResult by mutableStateOf(false)
    var dirty by mutableStateOf(false)
    var ask by mutableStateOf("")
    var revoke by mutableStateOf("")
    var sources by mutableStateOf(J())
    var pending by mutableStateOf<(() -> Unit)?>(null)
    val ready get()=!b.busy && pending==null
    // Bites.fetch exposes share_expired through its translated error. Only an
    // incoming share can reach this terminal state. A network failure can retry.
    val expired get()=!b.busy && (screen=="opening" || screen=="reader") && b.error=="分享已过期或撤回"
    val incoming get()=b.target.item?.takeIf{!plan && validId(it.id()) && it.s("campus")==b.f.campus}?.let{
        obj("id" to it.id(),"name" to it.s("name"),"place" to it.s("place"),"stall" to it.s("stall"),
            "spec" to it.s("spec"),"kind" to "offer","detail" to it)
    }
    fun fetch(suffix:String,body:J?=null,done:(J)->Unit){
        if(!ready)return
        message=""
        b.fetch(root+suffix,body,done)
    }
    fun write(suffix:String,body:J,done:(J)->Unit){
        if(!ready)return
        val data=body.withField("requestId",UUID.randomUUID().toString())
        pending={b.fetch(root+suffix,data){result->pending=null;done(result)}}
        pending?.invoke()
    }
    fun start(){
        val link=b.target.id
        if(link.isNotBlank() && b.target.item==null){
            token=link
            openCode()
        }else home()
    }
    fun home(){
        showResult=false
        pending=null;dirty=false;screen="index";index=J();doc=J();token=""
        fetch(""){index=it}
    }
    fun load(id:String){
        dirty=false;screen="loading";doc=obj("id" to id)
        fetch("/read",obj("id" to id,"scope" to listScope(b.f))){doc=it;screen="edit"}
    }
    fun openCode(){
        val code=collectionCode(kind,token)
        if(code==null){message="内容不完整或包含冲突的目标，请只粘贴同一份分享。";return}
        token=code;screen="opening";doc=J()
        fetch("/open",obj("code" to code,"scope" to listScope(b.f))){doc=it;screen="reader"}
    }
    fun duplicate(){
        write("/copy",obj("code" to token,"scope" to listScope(b.f))){
            load(it.id())
            message="已复制为你的私密副本"
        }
    }
    fun create(){
        doc=if(plan)newPlan(b) else obj("title" to "爱吃清单","campus" to b.f.campus,"entries" to listOfNotNull(incoming))
        dirty=true;screen="edit";message=""
    }
    fun update(next:J){
        doc=if(plan)next.withField("unchecked",true) else next
        dirty=true;message=""
    }
    fun save(){
        val data=obj("document" to if(plan)planPayload(doc) else listPayload(doc),
            "baseRevision" to doc.i("revision"),"scope" to listScope(b.f))
        if(doc.id().isNotEmpty())data.put("id",doc.id())
        write("/save",data){load(it.id());message="已保存 · 仅自己可见"}
    }
    fun confirm(){
        val action=ask
        ask=""
        when(action){
            "删除"->write("/delete",obj("id" to doc.id(),"baseRevision" to doc.i("revision"))){home()}
            "撤回分享"->write("/revoke",obj("id" to doc.id(),"code" to revoke)){load(doc.id())}
            "放弃修改"->home()
            "复制为我的副本"->duplicate()
            "重新生成"->assess(true)
            "清空各餐"->update(clearUnlocked(doc))
            "确认替换"->pickSlot(this,doc.rows("slots").first{it.s("period")==target}.o("suggestion"))
        }
    }
    fun search(offset:Int=0){
        val filter=obj("scope" to listScope(b.f).put("campus",doc.s("campus")),
            "q" to query.trim(),"favorite" to favorite,"offset" to offset)
        if(plan)filter.put("kind",if(target=="place")"place" else "offer")
        if(plan && target!="place"){
            val scope=filter.getJSONObject("scope").put("day",doc.s("day")).put("period",target)
            doc.rows("slots").first{it.s("period")==target}.limitCents()?.let{
                scope.setLimit(minOf(it,b.f.limitCents?:50000))
            }
        }
        options=J()
        fetch("/options",filter){options=it}
    }
    fun picker(where:String,star:Boolean=false){
        target=where;query="";favorite=star;screen="picker"
        search()
    }
    fun picked(row:J){
        if(plan){pickSlot(this,row);return}
        val entries=doc.rows("entries")
        if(entries.any{it.id()==row.id() && it.s("kind")==row.s("kind")}){
            message="已经在清单里";return
        }
        if(entries.size>=60){message="每份清单最多 60 项";return}
        update(doc.withField("entries",entries+row))
        screen="edit"
    }
    fun assess(generate:Boolean){
        val data=obj("scope" to listScope(b.f),"document" to planPayload(doc))
        fetch(if(generate)"/generate" else "/check",data){result->
            doc=result.withField("id",doc.id()).withField("revision",doc.i("revision")).withField("grants",doc.rows("grants"))
            showResult=true
            if(generate)dirty=true
            message=if(generate)"已生成草稿，请核对后保存" else "已按当前价格、供应和忌口核对"
        }
    }
    fun back(){
        if(b.busy)return
        if(expired){home();return}
        if(pending!=null){message="上次操作尚未确认，请重试或刷新";return}
        when(screen){
            "index"->b.back()
            "picker","choose","shared"->if(doc.id().isNotEmpty() && screen=="shared")load(doc.id()) else screen="edit"
            "preview"->screen="choose"
            "edit"->if(dirty)ask="放弃修改" else home()
            else->home()
        }
    }
}

@Composable
private fun Caption(text:String)=Text(text,style=MaterialTheme.typography.bodySmall,color=Muted)
@Composable
private fun Actions(content:@Composable ()->Unit){
    FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){content()}
}
@Composable
private fun Choice(label:String,on:Boolean,enabled:Boolean,change:(Boolean)->Unit){
    Row(Modifier.fillMaxWidth().heightIn(min=48.dp).toggleable(on,enabled,Role.Checkbox,change),
        verticalAlignment=Alignment.CenterVertically){
        Checkbox(on,null,enabled=enabled)
        Text(label,Modifier.padding(horizontal=10.dp))
    }
}
@Composable
internal fun ShareChooser(doc:J,plan:Boolean,ready:Boolean,submit:(J)->Unit){
    var picks by remember(doc){mutableStateOf(emptySet<Int>())}
    var notes by remember(doc){mutableStateOf(emptySet<Int>())}
    var days by remember(doc){mutableIntStateOf(7)}
    Caption(if(plan)"公开整份菜单的名称、校区、日期、餐次和菜名（含手填内容），不分享预算或个人记录。"
        else "选择要分享的条目。清单名称、校区会一同展示，备注默认保密。")
    if(!plan)doc.rows("entries").forEachIndexed { i,item->
        Choice(item.s("name"),i in picks,ready){on->
            picks=if(on)picks+i else picks-i
            if(!on)notes=notes-i
        }
        Caption(item.location())
        if(i in picks && item.s("note").isNotBlank()){
            Caption(item.s("note"))
            Choice("公开这条备注",i in notes,ready){notes=if(it)notes+i else notes-i}
        }
    }
    Caption("有效期")
    Actions{for(d in listOf(1,3,7,30))FilterChip(days==d,{days=d},label={Text("$d 天")},enabled=ready)}
    Primary("预览公开内容",enabled=ready && (plan || picks.isNotEmpty())){
        submit(collectionSelection(doc,plan,picks,notes,days))
    }
}

@Composable
private fun Entry(row:J){
    val data=row.o("detail")
    val media=data.authorizedPhoto(photoTime(data.optJSONObject("media")))
    Row(horizontalArrangement=Arrangement.spacedBy(10.dp),verticalAlignment=Alignment.CenterVertically){
        if(media!=null)CloudPhoto(media,Modifier.size(68.dp))
        Column(Modifier.weight(1f)){
            val kind=when(row.s("kind")){"place"->"店铺";"window"->"窗口";else->"菜品"}
            Text(row.s("name")+" · "+kind,style=MaterialTheme.typography.titleMedium)
            if(kind!="店铺")Caption(listOf(row.location(),row.s("spec")).filter{it.isNotBlank()}.joinToString(" · "))
            val reason=row.s("reason").ifEmpty{data.s("reason")}
            if(reason.isNotBlank())Text(reason,color=MaterialTheme.colorScheme.error)
            if(data.id().isNotBlank() && reason.isBlank()){
                if(kind=="菜品")Text(data.money())
                else Caption("可选 "+row.i("available")+" 道，例如 "+data.s("name")+" "+data.money())
            }
        }
    }
}

@Composable
private fun ListEditor(s:Library){
    s.incoming?.takeIf{item->s.doc.s("campus")==s.b.f.campus && s.doc.rows("entries").none{it.id()==item.id()}}?.let{
        Primary("添加"+it.s("name"),enabled=s.ready){s.picked(it)}
    }
    Actions{
        Secondary("从收藏添加",enabled=s.ready){s.picker("list",true)}
        Secondary("添加菜品、窗口或店铺",enabled=s.ready){s.picker("list")}
    }
    val rows=s.doc.rows("entries")
    if(rows.isEmpty())Caption("选几道常吃的菜，也可以把整个窗口放进来。")
    rows.forEachIndexed{i,e->
        HorizontalDivider()
        Entry(e)
        OutlinedTextField(e.s("note"),{v->
            s.update(s.doc.withField("entries",rows.toMutableList().apply{set(i,e.withField("note",v.take(120)))}))
        },label={Text("私密备注")},modifier=Modifier.fillMaxWidth(),singleLine=true,enabled=s.ready)
        Actions{
            if(i>0)TextButton({s.update(s.doc.withField("entries",moveEntry(rows,i,-1)))},enabled=s.ready){Text("上移")}
            if(i<rows.lastIndex)TextButton({s.update(s.doc.withField("entries",moveEntry(rows,i,1)))},enabled=s.ready){Text("下移")}
            TextButton({s.update(s.doc.withField("entries",rows.filterIndexed{n,_->n!=i}))},enabled=s.ready){Text("移除")}
        }
    }
}

@Composable
private fun LibraryIndex(s:Library){
    Caption("默认私密，只有你主动创建的分享链接能让朋友查看所选内容。")
    s.incoming?.let{Text(it.s("name")+" · 新建清单，或打开现有清单添加")}
    Primary(if(s.plan)"新建每日菜单" else "新建清单",enabled=s.ready){s.create()}
    OutlinedTextField(s.token,{s.token=it},label={Text("分享码或链接")},maxLines=4,
        modifier=Modifier.fillMaxWidth(),enabled=s.ready)
    Actions{
        Secondary("打开分享",enabled=s.ready && s.token.isNotBlank()){s.openCode()}
        TextButton({s.home()},enabled=s.ready){Text("刷新列表")}
    }
    if(s.index.has("items") && s.index.rows().isEmpty())Caption("还没有保存的"+s.noun)
    s.index.rows().forEach{row->
        HorizontalDivider()
        Row(verticalAlignment=Alignment.CenterVertically){
            Column(Modifier.weight(1f)){
                Text(row.s("title"),style=MaterialTheme.typography.titleMedium)
                Caption(listOf(row.s("campus"),row.s("day"),row.i("count").toString()+" 项")
                    .filter{it.isNotBlank()}.joinToString(" · "))
            }
            TextButton({s.load(row.id())},enabled=s.ready){Text("查看与编辑")}
        }
    }
}

@Composable
private fun Picker(s:Library){
    OutlinedTextField(s.query,{s.query=it.take(48)},label={Text("按菜名、店铺或窗口搜索")},
        singleLine=true,modifier=Modifier.fillMaxWidth(),enabled=s.ready)
    Actions{
        Primary("搜索",enabled=s.ready){s.search()}
        if(!s.plan)Secondary(if(s.favorite)"显示全部" else "只看收藏",enabled=s.ready){
            s.favorite=!s.favorite;s.search()
        }
        TextButton(s::back,enabled=s.ready){Text("取消")}
    }
    val items=s.options.rows()
    if(s.options.has("items") && items.isEmpty())Caption(if(s.favorite)"收藏里没有匹配条目" else "暂无匹配内容")
    items.forEach{row->
        HorizontalDivider()
        Entry(row)
        Secondary("选用"+row.s("name"),enabled=s.ready){s.picked(row)}
    }
    val offset=s.options.i("offset")
    Actions{
        if(offset>0)Secondary("上一页",enabled=s.ready){s.search((offset-24).coerceAtLeast(0))}
        if(offset+items.size<s.options.i("total"))Secondary("下一页",enabled=s.ready){s.search(offset+items.size)}
    }
}

private fun sendLink(ctx:Context,s:Library,code:String){
    val link=shareText(s.kind,code)
    val intent=Intent(Intent.ACTION_SEND).setType("text/plain")
        .putExtra(Intent.EXTRA_TEXT,link)
    try{ctx.startActivity(Intent.createChooser(intent,"发送给朋友"))}
    catch(_:ActivityNotFoundException){s.message="没有可用的分享应用，可直接告知对方分享码"}
}

@Composable
private fun SharedLink(s:Library,row:J){
    val ctx=LocalContext.current
    val code=row.s("code")
    Text("分享码 "+code,style=MaterialTheme.typography.titleMedium)
    Caption(stamp(row.optLong("expiresAt"))+" 前有效 · 北京时间")
    Actions{
        Secondary("复制全文",enabled=s.ready){copyShare(ctx,s.kind,code);s.message="已复制分享内容"}
        Secondary("系统分享",enabled=s.ready){sendLink(ctx,s,code)}
        TextButton({s.revoke=code;s.ask="撤回分享"},enabled=s.ready){Text("撤回分享")}
    }
}

@Composable
private fun Reader(s:Library,preview:Boolean){
    val doc=if(preview)s.preview.o("document") else s.doc
    Text(doc.s("title"),style=MaterialTheme.typography.titleLarge)
    Caption(doc.s("campus")+" · "+if(preview)"公开预览 · 有效 "+s.preview.i("days")+" 天"
        else doc.s("source")+" · "+stamp(doc.optLong("expiresAt"))+" 前有效")
    if(!preview)Text("按你的条件，有 "+doc.i("available")+" 道可选")
    if(s.plan)PlanReader(doc,preview) else doc.rows("entries").forEach{item->
        HorizontalDivider()
        Entry(item)
        if(item.s("note").isNotEmpty())Text(item.s("note"))
    }
    Caption(COPY_BOUNDARY)
    if(preview){
        Caption("请检查名称、手填内容及备注中是否包含私人信息。")
        Primary("确认生成分享链接",enabled=s.ready){
            s.write("/share",s.request.withField("previewHash",s.preview.s("previewHash"))){
                s.preview=it;s.screen="shared"
            }
        }
    }else Actions{
        Primary("复制为我的副本",enabled=s.ready){s.ask="复制为我的副本"}
        Secondary("重新核对",enabled=s.ready){s.openCode()}
    }
}

private fun newPlan(b:Bites)=obj("title" to "每日菜单","campus" to b.f.campus,"day" to b.f.day,
    "slots" to b.cfg.strings("periods").take(3).map{obj("period" to it)})

internal fun planPayload(doc:J)=obj("title" to doc.s("title").trim(),"campus" to doc.s("campus"),
    "day" to doc.s("day"),"slots" to doc.rows("slots").map{slot->
        obj("period" to slot.s("period"),"offer" to slot.s("offer"),"manual" to slot.s("manual").trim(),
            "locked" to slot.optBoolean("locked")).setLimit(slot.limitCents())
    }).apply{
        setLimit(doc.limitCents("dayBudget"),"dayBudget")
        listOf("sourceListId","placeId").forEach{key->if(doc.s(key).isNotEmpty())put(key,doc.s(key))}
    }

private fun validPlan(doc:J):Boolean{
    fun budget(value:String,max:Int)=value.isBlank() || parseFen(value,max*100)!=null
    val day=runCatching{LocalDate.parse(doc.s("day"))}.getOrNull()?:return false
    return day.year in 1..9999 && doc.s("title").isNotBlank() && budget(doc.amountText("dayBudget"),2000) &&
        doc.rows("slots").isNotEmpty() && doc.rows("slots").all{budget(it.amountText(),500)}
}

private fun blankSlot(slot:J)=obj("period" to slot.s("period"),"budget" to slot.amountText())
internal fun clearUnlocked(doc:J)=doc.withField("slots",doc.rows("slots").map{
    if(it.optBoolean("locked"))it else blankSlot(it)
})

private fun Library.slotChange(period:String,next:J){
    update(doc.withField("slots",doc.rows("slots").map{if(it.s("period")==period)next else it}))
}

private fun pickSlot(s:Library,row:J){
    if(s.target=="place"){
        s.update(s.doc.withField("placeId",row.id()).withField("sourcePlace",row.s("name")))
    }else{
        val slot=s.doc.rows("slots").first{it.s("period")==s.target}
        if(slot.optBoolean("locked"))return
        s.slotChange(s.target,blankSlot(slot).put("offer",row.id()).put("name",row.s("name"))
            .put("place",row.s("place")).put("stall",row.s("stall")).put("spec",row.s("spec")))
    }
    s.screen="edit"
}

@Composable
private fun SlotInfo(slot:J,checked:Boolean){
    val label=slot.s("manual").ifEmpty{slot.s("name")}.ifBlank{"待安排"}
    val detail=slot.o("detail")
    Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)){
        if(checked)detail.authorizedPhoto(photoTime(detail.optJSONObject("media")))?.let{CloudPhoto(it,Modifier.size(68.dp))}
        Column(Modifier.weight(1f)){
            Text(slot.s("period")+" · "+label,style=MaterialTheme.typography.titleMedium)
            if(slot.s("offer").isNotEmpty())Caption(listOf(slot.location(),slot.s("spec")).filter{it.isNotBlank()}.joinToString(" · "))
            if(checked){
                if(slot.s("reason").isNotEmpty())Text(slot.s("reason"),color=MaterialTheme.colorScheme.error)
                if(detail.id().isNotEmpty()){
                    if(!detail.isNull("priceCents"))Text(detail.money())
                    val source=detail.s("supplySource").ifEmpty{detail.s("source")}.originText()
                    Caption(if(source=="课程参考")source else source+" · "+stamp(detail.optLong("verifiedAt")))
                }
            }
        }
    }
}

@Composable
private fun PlanReader(doc:J,preview:Boolean){
    Text(doc.s("day")+" · 整份菜单")
    doc.rows("slots").forEach{
        HorizontalDivider()
        SlotInfo(it,!preview)
    }
    if(!preview)Caption("复制时不符合你条件的菜会留空，手填内容仅作计划。")
}

@Composable
private fun Budget(label:String,value:String,ready:Boolean,change:(String)->Unit){
    OutlinedTextField(value,{v->change(v)},label={Text(label)},
        singleLine=true,modifier=Modifier.fillMaxWidth(),enabled=ready)
}

@Composable
private fun PlanSlot(s:Library,slot:J,checked:Boolean){
    val meal=slot.s("period")
    val locked=slot.optBoolean("locked")
    val enabled=s.ready && !locked
    val detail=slot.o("detail")
    HorizontalDivider()
    SlotInfo(slot,checked)
    var expanded by remember(meal){mutableStateOf(false)}
    TextButton({expanded=!expanded},enabled=s.ready){
        Text(if(expanded)"收起"+meal else if(locked)"调整"+meal+"（已锁定）" else "调整"+meal)
    }
    if(expanded){
        Choice("锁定"+meal,locked,s.ready){s.slotChange(meal,slot.withField("locked",it))}
        Budget(meal+"上限（元，选填）",slot.amountText(),enabled){s.slotChange(meal,slot.withField("budget",it).apply{remove("budgetCents")})}
        if(slot.s("offer").isEmpty())OutlinedTextField(slot.s("manual"),{
            s.slotChange(meal,blankSlot(slot).put("manual",it.take(48)))
        },singleLine=true,label={Text("手填"+meal+"，仅作计划")},modifier=Modifier.fillMaxWidth(),enabled=enabled)
        Actions{
            Secondary(if(slot.s("offer").isBlank())"自选"+meal else "换菜",enabled=enabled && validPlan(s.doc)){s.picker(meal)}
            if(slot.s("offer").isNotBlank() || slot.s("manual").isNotBlank())
                TextButton({s.slotChange(meal,blankSlot(slot))},enabled=enabled){Text("移除菜品")}
        }
    }
    if(checked)slot.optJSONObject("suggestion")?.let{next->
        Caption(next.location()+" · "+next.s("spec"))
        Secondary("换成"+next.s("name")+" "+next.money(),enabled=enabled){s.target=meal;s.ask="确认替换"}
    }
    if(checked && slot.s("reason").isEmpty() && detail.id().isNotEmpty() && !s.dirty &&
        s.doc.s("day")==s.b.f.day && s.doc.s("campus")==s.b.f.campus && meal==s.b.f.period){
        Primary("吃过了，去确认",enabled=s.ready){s.b.go(Route.Eat,detail)}
    }
}

@Composable
private fun PlanEditor(s:Library){
    val doc=s.doc
    val checked=doc.has("totalCents") && !doc.optBoolean("unchecked")
    val slots=doc.rows("slots")
    val periods=s.b.cfg.strings("periods")
    val base=runCatching{LocalDate.parse(s.b.f.day)}.getOrNull()
    if(s.showResult){
        if(checked){
            Text("已安排 "+doc.i("available")+"/"+slots.size+" 餐",style=MaterialTheme.typography.headlineSmall,
                modifier=Modifier.semantics{liveRegion=androidx.compose.ui.semantics.LiveRegionMode.Polite})
            Text("已安排部分合计 ¥"+yuan(doc.i("totalCents")),style=MaterialTheme.typography.titleMedium,color=Jade)
            for(slot in slots){
                val reason=slot.s("reason")
                val detail=slot.o("detail")
                Text(slot.s("period")+"　"+if(reason.isNotEmpty())reason else detail.s("name")+"　¥"+yuan(detail.i("priceCents")),
                    style=MaterialTheme.typography.bodyMedium)
            }
        }else Caption("已修改计划，请重新核对后再开餐。")
        Actions{
            if(s.dirty)Primary("保存每日菜单",enabled=s.ready && validPlan(doc)){s.save()}
            Secondary("开餐复核",enabled=s.ready && validPlan(doc)){s.assess(false)}
            TextButton({s.showResult=false},enabled=s.ready){Text("修改条件")}
        }
        slots.forEach{slot->PlanSlot(s,slot,checked)}
        return
    }
    Caption("开餐前再核对供应、价格和忌口，计划不会自动记餐。")
    OutlinedTextField(doc.s("day"),{s.update(doc.withField("day",it.take(10)))},
        singleLine=true,label={Text("日期 YYYY-MM-DD")},enabled=s.ready,modifier=Modifier.fillMaxWidth())
    Actions{
        if(base!=null)listOf("今天","明天","后天").forEachIndexed{i,name->
            val date=base.plusDays(i.toLong()).toString()
            FilterChip(doc.s("day")==date,{s.update(doc.withField("day",date))},label={Text(name)},enabled=s.ready)
        }
    }
    Caption("选择餐次，取消勾选将移除该餐。锁定后重排会保留原菜。")
    Actions{
        periods.forEach{meal->
            val slot=slots.find{it.s("period")==meal}
            FilterChip(slot!=null,{
                val changed=if(slot==null)slots+obj("period" to meal) else slots-slot
                s.update(doc.withField("slots",changed.sortedBy{periods.indexOf(it.s("period"))}))
            },label={Text(meal)},enabled=s.ready && slot?.optBoolean("locked")!=true)
        }
    }
    Budget("全日上限（元，选填）",doc.amountText("dayBudget"),s.ready){s.update(doc.withField("dayBudget",it).apply{remove("dayBudgetCents")})}
    Caption("每餐沿用选餐条件，也可在下方设上限。无法核实的餐次不计入合计。")
    if(doc.s("sourceListId").isNotBlank())Text("清单 · "+doc.s("sourceTitle"))
    if(doc.s("placeId").isNotBlank())Text("地点 · "+doc.s("sourcePlace"))
    Actions{
        Secondary("从清单选",enabled=s.ready){s.b.fetch("/v2/lists"){s.sources=it}}
        Secondary("选地点",enabled=s.ready){s.picker("place")}
        if(doc.s("sourceListId").isNotBlank() || doc.s("placeId").isNotBlank())
            TextButton({s.update(doc.withField("placeId","").withField("sourceListId",""));s.sources=J()},enabled=s.ready){Text("清除来源")}
    }
    if(s.sources.has("items")){
        val available=s.sources.rows().filter{it.s("campus")==doc.s("campus")}
        if(available.isEmpty())Caption("本校区还没有清单，你也可以按地点生成。")
        available.forEach{row->
            Secondary(row.s("title")+" · "+row.i("count")+" 项",enabled=s.ready){
                s.update(doc.withField("sourceListId",row.id()).withField("sourceTitle",row.s("title")))
                s.sources=J()
            }
        }
        TextButton({s.sources=J()}){Text("收起清单")}
    }
    if(!validPlan(doc))Caption("请选至少一餐，核对名称和日期。每餐最高 500 元，全日最高 2000 元。金额须为正，最多两位小数。")
    Actions{
        Primary("生成每日菜单",enabled=s.ready && validPlan(doc)){
            if(slots.any{!it.optBoolean("locked") && (it.s("offer").isNotBlank() || it.s("manual").isNotBlank())})
                s.ask="重新生成" else s.assess(true)
        }
        Secondary("开餐复核",enabled=s.ready && validPlan(doc)){s.assess(false)}
        if(s.dirty)Secondary("保存每日菜单",enabled=s.ready && validPlan(doc) && doc.s("title").isNotBlank()){s.save()}
        TextButton({s.ask="清空各餐"},enabled=s.ready && slots.any{!it.optBoolean("locked")}){Text("清空各餐")}
    }
    if(checked){
        val label=if(slots.any{it.o("detail").s("supplySource")=="课程参考"})"已安排 " else "已核实 "
        Text(label+doc.i("available")+" 餐 · 合计 "+obj("priceCents" to doc.i("totalCents")).money())
    }
    else Caption("有待核实的安排，修改后请重新复核。")
    slots.forEach{slot->PlanSlot(s,slot,checked)}
}

@Composable
fun ListsPlans(b:Bites){
    val s=remember(b.target,b.me.s("uid")){Library(b,b.route==Route.Plans)}
    LaunchedEffect(s){snapshotFlow{b.busy}.first{!it};s.start()}
    BackHandler {s.back()}
    if(s.ask.isNotEmpty())AlertDialog(onDismissRequest={s.ask=""},title={Text(s.ask+"？")},
        text={Text(when(s.ask){
            "删除"->"会同时撤回该内容的全部分享链接。"+COPY_BOUNDARY
            "放弃修改"->"未保存的编辑将丢失。"
            "重新生成"->"保留锁定的餐次，重新安排其他餐次。"
            "清空各餐"->"仅清空未锁定的餐次。"
            "确认替换"->s.target+"将换成"+s.doc.rows("slots").first{it.s("period")==s.target}.o("suggestion").s("name")+"，请重新核对。"
            else->COPY_BOUNDARY
        })},confirmButton={TextButton(s::confirm,enabled=s.ready){Text("确认")}},
        dismissButton={TextButton({s.ask=""}){Text("取消")}})
    key(s.screen){
        val scroll=rememberScrollState()
        LaunchedEffect(s.showResult,s.message){if(s.showResult || s.message.isNotEmpty())scroll.scrollTo(0)}
        Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(horizontal=18.dp,vertical=8.dp),
            verticalArrangement=Arrangement.spacedBy(10.dp)){
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                Text(s.noun,Modifier.weight(1f),style=MaterialTheme.typography.headlineMedium)
                if(s.screen!="index")TextButton(s::back,enabled=s.ready || s.expired){Text("返回上页")}
            }
            if(s.expired){
                Text("请朋友重新分享。已复制的副本仍可在这里查看。")
                Secondary("换一条分享"){s.home()}
                return@Column
            }
            if(s.message.isNotEmpty())Text(s.message,color=Ink)
            if(!b.busy && s.pending!=null){
                Caption("暂时无法确认是否保存，请重试或刷新。")
                Actions{
                    Secondary("重试保存"){s.pending?.invoke()}
                    TextButton({s.home()}){Text("重新读取")}
                }
            }
            when(s.screen){
                "index"->LibraryIndex(s)
                "picker"->Picker(s)
                "opening","loading"->if(!b.busy){
                    if(s.screen=="opening")TextButton({s.home()}){Text("换一条分享")}
                    Secondary("重新读取"){
                        if(s.screen=="opening")s.openCode() else s.load(s.doc.id())
                    }
                }
                "edit"->{
                    Caption(s.doc.s("campus")+" · "+if(s.dirty)"未保存" else "私密原件")
                    if(!s.plan || !s.showResult)OutlinedTextField(s.doc.s("title"),{s.update(s.doc.withField("title",it.take(32)))},
                        label={Text(if(s.plan)"菜单名称" else "清单名称")},modifier=Modifier.fillMaxWidth(),
                        enabled=s.ready,singleLine=true)
                    if(s.plan)PlanEditor(s) else ListEditor(s)
                    if(!s.plan)Primary("保存"+s.noun,Modifier.fillMaxWidth(),
                        s.ready && s.dirty && s.doc.s("title").isNotBlank()){s.save()}
                    if(s.doc.id().isNotEmpty()){
                        Actions{
                            Secondary("选择分享内容",enabled=s.ready && !s.dirty){s.screen="choose"}
                            TextButton({s.ask="删除"},enabled=s.ready){Text("删除")}
                        }
                        if(s.doc.rows("grants").isNotEmpty())Caption("已创建的链接保留当时的快照。"+COPY_BOUNDARY)
                        s.doc.rows("grants").forEach{SharedLink(s,it)}
                    }
                }
                "choose"->ShareChooser(s.doc,s.plan,s.ready){request->
                    s.fetch("/preview",request){s.request=request;s.preview=it;s.screen="preview"}
                }
                "preview"->Reader(s,true)
                "reader"->Reader(s,false)
                "shared"->{Caption(COPY_BOUNDARY);SharedLink(s,s.preview)}
            }
            Spacer(Modifier.height(20.dp))
        }
    }
}
