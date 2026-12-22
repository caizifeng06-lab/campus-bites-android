@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.UUID

@Composable
fun Moderation(b:Bites) {
    when(b.route){
        Route.Correction -> b.target.item?.let{CorrectionForm(b,it)}
        Route.Changes,Route.Review -> ChangeList(b,b.route==Route.Review)
        else -> Unit
    }
}

// A missing POST reply is ambiguous. Only the original request can settle it.
internal fun resolveChange(entry:J,decision:J?,call:(String,J?)->J):J{
    val id=entry.id()
    if(!validId(id))throw CloudError(400,"bad_change")
    val item=entry.o("item")
    val path="/v1/changes/$id"
    fun matches(reply:J):Boolean{
        val fresh=reply.o("item")
        if(reply.id()!=id || listOf("operation","proof","groupId").any{reply.s(it)!=entry.s(it)} ||
            fresh.id()!=item.id() || fresh.s("campus")!=item.s("campus"))return false
        if(!item.isNull("price") && amount(fresh)!=amount(item))return false
        val result=reply.s("result")
        if(decision==null)return result in setOf("待审核","已驳回","已采纳","版本冲突","已撤回")
        if(reply.s("explanation")!=decision.s("reason"))return false
        return if(decision.optBoolean("ok"))result=="已采纳" || result=="版本冲突" else result=="已驳回"
    }
    try{
        val reply=if(decision==null)call("/v1/changes",entry) else call("$path/review",decision)
        if(matches(reply))return reply
    }catch(e:CloudError){
        if(e.status in 400..499)throw e
    }
    try{
        val found=call(path,null)
        if(matches(found))return found
    }catch(e:CloudError){
        if(e.status==401 || e.status==403)throw e
    }
    throw CloudError(0,"change_unconfirmed")
}

private fun amount(item:J):String =
    item.s("price").toBigDecimalOrNull()?.stripTrailingZeros()?.toPlainString().orEmpty()

@Composable
private fun Input(value:String,label:String,limit:Int,enabled:Boolean,price:Boolean=false,onChange:(String)->Unit){
    OutlinedTextField(value,{onChange(it.take(limit))},Modifier.fillMaxWidth(),enabled=enabled,
        singleLine=true,label={Text(label)},shape=RoundedCornerShape(14.dp),
        keyboardOptions=KeyboardOptions(keyboardType=if(price)KeyboardType.Decimal else KeyboardType.Text))
}

@Composable
private fun EvidenceChips(title:String,choices:List<String>,selected:Set<String>,enabled:Boolean,update:(Set<String>)->Unit){
    Text(title,style=MaterialTheme.typography.bodyMedium)
    FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
        choices.forEach{label->
            FilterChip(label={Text(label)},selected=label in selected,enabled=enabled,
                onClick={update(if(label in selected)selected-label else selected+label)})
        }
    }
}

internal enum class IngredientMode(val title:String,val wire:String){
    OMIT("不提交","omit"),CLEAR("清空配料","clear"),VERIFY("重新核实","verify");

    fun ready(tags:Set<String>,free:Set<String>,source:String)=
        this!=VERIFY || (source.trim().length in 1..160 && (tags.isNotEmpty() || free.isNotEmpty()))

    fun applyTo(row:J,tags:Set<String>,free:Set<String>,source:String){
        require(ready(tags,free,source))
        row.put("ingredientMode",wire)
        when(this){
            OMIT->Unit
            CLEAR->{row.put("tags",A()).put("knownFree",A())}
            VERIFY->row.put("tags",A(tags)).put("knownFree",A(free)).put("ingredientProof",source.trim())
        }
    }
}

@Composable
private fun CorrectionForm(b:Bites,x:J){
    val local=x.s("kind")=="校内"
    val existing=x.s("status")
    val operations=buildList{
        if(!local)add("周边纠错")
        else{
            if(existing=="窗口暂停" || existing=="窗口关闭"){
                add("窗口复业")
            }else{
                if(existing=="供应"){
                    add("价格变更")
                    if(x.active(b))add("售罄")
                }
                if(existing=="暂停供应" || existing=="售罄")add("重新供应")
                else add("核实供应")
                if(existing!="暂停供应")add("暂停供应")
                if(x.s("windowId").isNotEmpty()){
                    add("窗口暂停")
                    add("窗口关闭")
                }
                add("新增")
            }
        }
    }
    var op by remember(x){mutableStateOf(operations.first())}
    var open by remember {mutableStateOf(false)}
    var mode by remember(op){mutableStateOf(IngredientMode.OMIT)}
    var source by remember(op){mutableStateOf("")}
    var proof by remember(op){mutableStateOf("")}
    var price by remember(op){mutableStateOf(if(op=="新增")"" else amount(x))}
    var tags by remember(op){mutableStateOf(emptySet<String>())}
    var free by remember(op){mutableStateOf(emptySet<String>())}
    var name by remember(op){mutableStateOf("")}
    var stall by remember(op){mutableStateOf(x.s("stall"))}
    var place by remember(op){mutableStateOf(x.s("place"))}
    var spec by remember(op){mutableStateOf("")}
    val newId=remember(op){UUID.randomUUID().toString()}
    var group by remember(b.f.campus,x){mutableStateOf<J?>(null)}
    val requestKey=remember(x,op,group?.id(),proof,price,tags,free,mode,source,name,stall,place,spec,b.f.day,b.f.period){UUID.randomUUID().toString()}
    val needPrice=op in listOf("新增","价格变更","核实供应","重新供应","周边纠错")
    val parsed=price.takeIf{it.matches(Regex("""[0-9]{1,3}(?:\.[0-9]{1,2})?"""))}?.toBigDecimalOrNull()
    val focus=LocalFocusManager.current
    val editable=!b.busy
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal=18.dp,vertical=10.dp),
        verticalArrangement=Arrangement.spacedBy(10.dp)){
        Text("纠错",Modifier.semantics{heading()},style=MaterialTheme.typography.headlineMedium)
        Text(x.s("name")+" · "+x.money(),style=MaterialTheme.typography.titleMedium)
        Text(x.location()+" · "+b.f.day+" · "+b.f.period,color=Muted,style=MaterialTheme.typography.bodySmall)
        if(operations.size==1)Text(op,color=Jade)
        else{
            Row(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(12.dp)).padding(start=12.dp),
                verticalAlignment=androidx.compose.ui.Alignment.CenterVertically){
                Text(op,Modifier.weight(1f),color=Jade)
                TextButton({open=!open},enabled=editable){Text(if(open)"收起" else "更换类型")}
            }
            if(open)FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                operations.filter{it!=op}.forEach{option->
                    TextButton({op=option;open=false},enabled=editable){Text(option)}
                }
            }
        }
        if(op=="新增"){
            Input(name,"新增菜名",80,editable){name=it}
            Input(place,"食堂",80,editable){place=it}
            Input(stall,"窗口",100,editable){stall=it}
            Input(spec,"规格",100,editable){spec=it}
        }
        if(needPrice){
            Input(price,if(local)"核实价格（元）" else "参考价格（元）",6,editable,true){price=it}
            if(price.isNotEmpty() && parsed==null)Text("请输入最多两位小数的金额",color=MaterialTheme.colorScheme.error)
        }
        Input(proof,"证据或来源",160,editable){proof=it}
        if(local && needPrice){
            Text("口味与配料",style=MaterialTheme.typography.titleSmall)
            FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                IngredientMode.entries.filter{op=="价格变更" || it!=IngredientMode.CLEAR}.forEach{option->
                    FilterChip(selected=mode==option,onClick={mode=option},enabled=editable,
                        label={Text(option.title)})
                }
            }
            if(mode==IngredientMode.VERIFY){
                Input(source,"配料核实依据",160,editable){source=it}
                EvidenceChips("现场核实的口味",b.cfg.strings("tags"),tags,editable){tags=it}
                EvidenceChips("已确认不含的食材",b.cfg.strings("allergens"),free,editable){free=it}
            }
        }
        val hint=when{
            !local -> "仅纠正周边参考价，不会发布为本餐供应。"
            op=="窗口复业" -> "复业后需逐道重新核实，不沿用停业前的供应记录。"
            op.startsWith("窗口") -> "变更影响同一窗口的全部菜品，请核实窗口名称及营业状态。"
            op=="售罄" -> "审核后对所有人标为本餐售罄。若只想自己换菜，请返回选餐页。"
            mode==IngredientMode.VERIFY -> "请写明依据并选择已核实项，未勾选的配料视为未知。"
            mode==IngredientMode.CLEAR -> "采纳后会清空口味和不含项，配料改为未知。"
            op=="价格变更" -> "仅改价格。原有配料证据保留至原期限，过期视为未知。"
            needPrice -> "没有新证据的配料按未知处理。"
            else -> "仅影响这道菜的当前餐次。"
        }
        Text(hint,color=Muted,style=MaterialTheme.typography.bodySmall)
        if(b.me.s("role")=="student")GroupPicker(b,group){group=it}
        val ready=editable && proof.isNotBlank() && (!needPrice || parsed!=null) &&
            mode.ready(tags,free,source) && (op!="新增" || name.isNotBlank() && place.isNotBlank() && stall.isNotBlank())
        Primary("提交审核",Modifier.fillMaxWidth(),ready){
            focus.clearFocus()
            val row=obj("id" to x.id(),"kind" to x.s("kind"),"campus" to b.f.campus,"checked" to b.f.day,
                "period" to b.f.period,"name" to x.s("name"),"spec" to x.s("spec"),"place" to x.s("place"),
                "stall" to x.s("stall"),"revision" to x.i("revision"))
            if(local && needPrice)mode.applyTo(row,tags,free,source)
            if(needPrice)row.put("price",parsed!!.toDouble())
            if(op=="新增")row.put("id",newId).put("name",name.trim()).put("place",place.trim())
                .put("spec",spec.trim()).put("stall",stall.trim()).put("revision",0)
            val body=obj("id" to requestKey,"operation" to op,"proof" to proof.trim(),"item" to row)
            group?.let{body.put("groupId",it.id())}
            b.submitChange(body){
                b.back()
                b.go(Route.Changes)
            }
        }
        TextButton({b.go(Route.Changes)},enabled=editable){Text("查看纠错进度")}
    }
}

@Composable
private fun ChangeList(b:Bites,review:Boolean){
    var changes by remember {mutableStateOf<List<J>?>(null)}
    val allowed=b.me.s("role")=="maintainer" && b.f.campus in b.me.strings("scopes")
    if(review && !allowed){
        Text("无权审核当前校区",Modifier.padding(18.dp))
        return
    }
    fun load(){
        b.fetch("/v1/changes"){data->
            changes=data.rows().filter{r->
                if(review) !r.optBoolean("mine") && r.o("item").s("campus")==b.f.campus
                else r.optBoolean("mine")
            }.sortedByDescending{it.s("result")=="待审核"}
        }
    }
    LaunchedEffect(b.me,b.f.campus){load()}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(horizontal=18.dp,vertical=8.dp),
        verticalArrangement=Arrangement.spacedBy(12.dp)){
        item("top"){
            Row(Modifier.fillMaxWidth(),verticalAlignment=androidx.compose.ui.Alignment.CenterVertically){
                Text(if(review)"审核" else "纠错进度",Modifier.weight(1f).semantics{heading()},
                    style=MaterialTheme.typography.headlineMedium)
                TextButton({load()},enabled=!b.busy){Text("重查进度")}
            }
            Text(if(review)b.f.campus+"校区 · 仅可审核他人提交的申请" else "本人申请 · 采纳后才更新公共资料",
                color=Muted,style=MaterialTheme.typography.bodySmall)
            if(changes?.isEmpty()==true)Text("暂无申请",Modifier.padding(vertical=24.dp))
        }
        items(changes.orEmpty(),key={it.id()}){entry->
            AuditRow(b,entry,review && entry.optBoolean("canReview"),::load){reply->
                changes=changes.orEmpty().map{if(it.id()==reply.id())reply else it}
                if(reply.s("result")=="已采纳")b.refresh()
            }
        }
    }
}

internal fun J.ingredientDecision():String {
    val evidence=o("ingredients")
    return when(evidence.s("mode")){
        "verify"->"重新核实 · "+evidence.s("proof")
        "clear"->"清空口味与配料，按未知处理"
        "omit"->if(s("operation")=="价格变更") "仅改价格，配料核实期限不变" else "配料未知"
        else->""
    }
}

@Composable
private fun AuditRow(b:Bites,entry:J,canReview:Boolean,reload:()->Unit,done:(J)->Unit){
    val food=entry.o("item")
    val old=entry.o("old")
    val operation=entry.s("operation")
    val format=DateTimeFormatter.ofPattern("MM-dd HH:mm")
    fun stamp(ms:Long)=Instant.ofEpochMilli(ms).atOffset(ZoneOffset.ofTotalSeconds(b.cfg.i("utcOffset")*60)).format(format)
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceVariant,RoundedCornerShape(16.dp))
        .padding(14.dp),verticalArrangement=Arrangement.spacedBy(7.dp)){
        ChangeStatus(entry)
        Text(food.s("name")+" · "+operation,style=MaterialTheme.typography.titleMedium)
        Text(food.location()+" · "+food.s("period"),color=Muted,style=MaterialTheme.typography.bodySmall)
        if(operation in listOf("新增","核实供应","价格变更","重新供应","周边纠错")){
            Text(old.money()+" → "+amount(food).let{if(it.isBlank())"待核价" else "¥$it"},color=Ink)
            entry.ingredientDecision().takeIf{it.isNotBlank()}?.let{Text(it)}
            if(food.strings("tags").isNotEmpty()) Text("口味 · "+food.strings("tags").joinToString("、"))
            if(entry.o("ingredients").s("mode")!="omit" || operation!="价格变更")Text("确认不含 · "+food.strings("knownFree").joinToString("、").ifBlank{"暂无证据"},
                style=MaterialTheme.typography.bodySmall)
        }else Text(old.s("status")+" → "+operation)
        Text(entry.s("proof"))
        Text(entry.s("author")+" · "+stamp(entry.optLong("at")),style=MaterialTheme.typography.bodySmall,color=Muted)
        if(entry.optLong("reviewed")>0){
            HorizontalDivider()
            Text(entry.s("explanation"),color=Ink)
            Text(entry.s("reviewer")+" · "+stamp(entry.optLong("reviewed")),color=Muted,style=MaterialTheme.typography.bodySmall)
        }
        entry.s("groupName").takeIf{it.isNotEmpty()}?.let{Text(it,color=Muted)}
        Text("申请编号 · "+entry.id(),style=MaterialTheme.typography.bodySmall,color=Muted)
        PersonalActions(b,entry,reload)
        if(canReview){
            var reason by remember(entry.id()){mutableStateOf("")}
            var decision by remember(entry.id()){mutableStateOf<Boolean?>(null)}
            val focus=LocalFocusManager.current
            Input(reason,"审核理由",160,!b.busy){reason=it;decision=null}
            val vote=decision
            if(vote==null)FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                Primary("采纳",enabled=reason.isNotBlank()&&!b.busy){focus.clearFocus();decision=true}
                Secondary("驳回",enabled=reason.isNotBlank()&&!b.busy){focus.clearFocus();decision=false}
            }else{
                Primary(if(vote)"确认采纳" else "确认驳回",Modifier.fillMaxWidth(),!b.busy){
                    b.submitChange(entry,obj("ok" to vote,"reason" to reason.trim()),done)
                }
                TextButton({decision=null},enabled=!b.busy){Text("返回修改")}
            }
        }
    }
}
