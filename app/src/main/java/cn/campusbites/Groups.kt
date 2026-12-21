package cn.campusbites

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import java.util.UUID

private fun Bites.readGroups(done:(J)->Unit) {
    val campus=f.campus
    fetch("/v2/groups?"+query("campus" to campus)){data->
        if(data.s("campus")!=campus || !data.has("items") || !data.has("changes") ||
            data.rows().any{!validId(it.id()) || it.s("campus")!=campus || it.i("revision")<1} ||
            data.rows("changes").any{!validId(it.id()) || it.s("campus")!=campus}){
            error="小组数据有变化，请刷新"
        }else done(data)
    }
}

@Composable
internal fun GroupPicker(b:Bites,selected:J?,select:(J?)->Unit){
    var choices by remember(b.f.campus){mutableStateOf<List<J>?>(null)}
    val focus=LocalFocusManager.current
    if(selected!=null){
        Text(selected.s("name")+" · 仅共享进度",style=MaterialTheme.typography.bodyMedium)
        TextButton({select(null)},enabled=!b.busy){Text("取消关联")}
    }else if(choices==null){
        TextButton({
            focus.clearFocus()
            b.readGroups{data-> choices=data.rows().filter{it.optBoolean("joined")} }
        },enabled=!b.busy){Text("关联维护小组")}
    }else{
        Text(if(choices.isNullOrEmpty())"尚未加入小组。可以个人提交，或在我的页面加入。"
            else "组员只能看到申请进度，看不到证据和个人信息。",style=MaterialTheme.typography.bodySmall,color=Muted)
        choices.orEmpty().forEach{group->
            Secondary(group.s("name"),enabled=!b.busy){select(group);choices=null}
        }
        TextButton({choices=null},enabled=!b.busy){Text("取消")}
    }
}

@Composable
private fun ConfirmAction(label:String,enabled:Boolean,onConfirm:()->Unit){
    var asking by remember(label){mutableStateOf(false)}
    if(!asking)Secondary(label,enabled=enabled){asking=true}
    else Row(verticalAlignment=Alignment.CenterVertically){
        Primary("确认"+label.take(2),enabled=enabled){asking=false;onConfirm()}
        TextButton({asking=false},enabled=enabled){Text("取消")}
    }
}

@Composable
internal fun PersonalActions(b:Bites,row:J,refresh:()->Unit){
    if(!row.optBoolean("mine") || !validId(row.id()))return
    fun post(action:String){
        b.fetch("/v1/changes/"+row.id()+"/"+action,J()){refresh()}
    }
    when{
        row.optBoolean("canWithdraw") && row.s("result")=="待审核"->
            ConfirmAction("撤回申请",!b.busy){post("withdraw")}
        row.optBoolean("unread")->TextButton({post("read")},enabled=!b.busy){Text("标为已读")}
        row.s("result") in listOf("已采纳","已驳回","版本冲突")->
            Text("已读",style=MaterialTheme.typography.bodySmall,color=Muted)
    }
}

internal fun J.conflictSummary():String{
    val snapshot=o("current")
    if(!validId(snapshot.id()) || snapshot.id()!=o("item").id())return ""
    val price=if(snapshot.s("status")=="供应" && validQuote(snapshot))snapshot.money() else "待核实"
    return "冲突时 · $price"
}

@Composable
internal fun ChangeStatus(row:J){
    val conflict=row.s("result")=="版本冲突"
    val color=if(conflict)MaterialTheme.colorScheme.error else Jade
    Text(row.s("result"),color=color,style=MaterialTheme.typography.labelLarge)
    if(conflict){
        Text("目录已更新，原申请未采纳，请核对后重新提交。",color=color,style=MaterialTheme.typography.bodyMedium)
        row.conflictSummary().takeIf{it.isNotEmpty()}?.let{Text(it,style=MaterialTheme.typography.titleSmall)}
    }
}

@Composable
internal fun Groups(b:Bites){
    if(b.me.s("role")!="student"){
        Text("维护小组仅开放给学生",Modifier.padding(18.dp))
        return
    }
    val campus=b.f.campus
    var data by remember(campus,b.me){mutableStateOf<J?>(null)}
    var name by remember(campus){mutableStateOf("")}
    val request=remember(campus,name){UUID.randomUUID().toString()}
    val focus=LocalFocusManager.current
    fun load(){b.readGroups{data=it}}
    LaunchedEffect(campus,b.me){load()}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(18.dp,10.dp,18.dp,32.dp),
        verticalArrangement=Arrangement.spacedBy(12.dp)){
        item("title"){
            Row(verticalAlignment=Alignment.CenterVertically){
                Text("维护小组",Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.headlineMedium)
                TextButton({load()},enabled=!b.busy){Text("刷新")}
            }
            Text(campus+" · 自愿核价，组员没有审核权。提交时可选择共享进度。",style=MaterialTheme.typography.bodySmall,color=Muted)
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(name,{name=it.take(12)},Modifier.fillMaxWidth(),singleLine=true,enabled=!b.busy,
                label={Text("小组名称")},shape=RoundedCornerShape(14.dp))
            Text("2–12 个汉字，请勿填写姓名、学号或联系方式",style=MaterialTheme.typography.bodySmall,color=Muted)
            Spacer(Modifier.height(8.dp))
            Primary("创建小组",enabled=data!=null && !b.busy && name.matches(Regex("[一-鿿]{2,12}"))){
                focus.clearFocus()
                b.fetch("/v2/groups",obj("requestId" to request,"campus" to campus,"name" to name)){name="";load()}
            }
        }
        if(data!=null && data!!.rows().isEmpty())item{Text("还没有维护小组",color=Muted)}
        items(data?.rows().orEmpty(),key={it.id()}){g->
            val joined=g.optBoolean("joined")
            val status=when{
                g.optBoolean("founder")->"我创建的"
                joined->"已加入"
                else->"未加入"
            }
            val key=remember(g.id(),g.i("revision")){UUID.randomUUID().toString()}
            Column(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(16.dp)).padding(14.dp),
                verticalArrangement=Arrangement.spacedBy(6.dp)){
                Text(g.s("name"),style=MaterialTheme.typography.titleMedium)
                Text("${g.i("members")} 人 · $status",style=MaterialTheme.typography.bodySmall,color=Muted)
                ConfirmAction(if(joined)"退出小组" else "加入小组",!b.busy){
                    val action=if(joined)"leave" else "join"
                    b.fetch("/v2/groups/"+g.id()+"/"+action,obj("requestId" to key,"baseRevision" to g.i("revision"))){load()}
                }
            }
        }
        item("updates"){
            Text("小组动态",style=MaterialTheme.typography.titleMedium)
            data?.let{
                val n=it.i("unread")
                if(n>0)Text("$n 条未读结果",color=Jade)
                if(it.rows("changes").isEmpty())Text("暂时没有关联申请",color=Muted)
            }
        }
        items(data?.rows("changes").orEmpty(),key={"activity"+it.id()}){r->
            Column(verticalArrangement=Arrangement.spacedBy(5.dp)){
                HorizontalDivider()
                Text(r.s("name")+" · "+r.s("operation"),style=MaterialTheme.typography.titleSmall)
                Text(listOf(r.s("groupName"),r.s("checked"),r.s("period"),r.location()).filter{it.isNotBlank()}.joinToString(" · "),
                    color=Muted,style=MaterialTheme.typography.bodySmall)
                ChangeStatus(r)
                PersonalActions(b,r){load()}
            }
        }
    }
}
