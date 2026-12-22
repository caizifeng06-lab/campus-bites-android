package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
internal fun OrderBook(b:Bites, report:J, manual:Boolean=false) {
    var editing by remember(report){mutableStateOf<J?>(if(manual)J() else null)}
    var expanded by remember{mutableStateOf(false)}
    val entry=editing
    if(entry==null){
        ChoiceGroup {
            Secondary("手录订单", enabled=!b.busy){editing=J()}
            ScanOrders(b){editing=J()}
            if(report.i("ordered")>0)Secondary(if(expanded)"收起订单" else "查看订单",enabled=!b.busy){expanded=!expanded}
        }
        if(expanded) report.rows("orders").forEach { order->
            Secondary((if(order.s("source")=="美团订单")"美团 · " else "")+
                    order.s("name").ifBlank{order.s("location")}+" · "+order.s("day").ifBlank{"日期不明"}+" · "+
                    (if(order.isNull("priceCents"))"未填金额" else order.money()),enabled=!b.busy){
                editing=order
            }
        }
        return
    }
    val old=entry.id().isNotEmpty()
    val imported=entry.s("source")=="美团订单"
    var shop by remember(entry){mutableStateOf(entry.s("location"))}
    var name by remember(entry){mutableStateOf(entry.s("name"))}
    var day by remember(entry){mutableStateOf(if(old)entry.s("day") else b.f.day)}
    var amount by remember(entry){mutableStateOf(if(entry.isNull("priceCents"))"" else entry.money().removePrefix("¥"))}
    var period by remember(entry){mutableStateOf(if(imported)entry.s("period") else entry.s("period").ifBlank{b.f.period})}
    var remove by remember(entry){mutableStateOf(false)}
    val okDay=orderDay(day,b.f.day)
    val price=orderAmount(amount)
    Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(6.dp)){
        Text(if(old)"修改订单" else "手录订单",style=MaterialTheme.typography.titleMedium)
        Text("只记下单。吃过后请另行记餐。",color=Muted)
        if(imported)OutlinedTextField(shop,{shop=it.take(100)},label={Text("美团店名")},singleLine=true,enabled=!b.busy)
        OutlinedTextField(name,{name=it.take(100)},label={Text("菜名")},singleLine=true,enabled=!b.busy)
        OutlinedTextField(day,{day=it.take(10)},label={Text("日期 YYYY-MM-DD，可留空")},singleLine=true,isError=!okDay,enabled=!b.busy)
        ChoiceGroup{
            b.cfg.strings("periods").forEach { p ->ChoicePill(p,p==period,enabled=!b.busy){period=if(imported && p==period)"" else p} }
        }
        OutlinedTextField(amount,{amount=it.take(8)},label={Text("金额（元），可留空")},singleLine=true,
            isError=amount.isNotEmpty() && price==null,enabled=!b.busy)
        if(!remove) Primary("保存订单",enabled=!b.busy && okDay && (name.isNotBlank() || imported && shop.isNotBlank()) && (amount.isEmpty()||price!=null)){
            val data=obj("name" to name.trim(),"day" to day,"period" to period,"priceCents" to price)
            if(imported)data.put("location",shop.trim())
            if(old)data.put("id",entry.id()) else data.put("source","手录订单")
            b.save("orders",data,"订单已保存，未改变就餐次数",Route.Report)
        }
        if(old)Secondary(if(remove)"确认删除订单" else "删除订单",enabled=!b.busy){
            if(remove)b.save("orders",obj("id" to entry.id(),"delete" to true),"订单已删除",Route.Report)
            else remove=true
        }
        Secondary("取消",enabled=!b.busy){editing=null}
    }
}

internal fun sameReceipt(a:J,b:J):Boolean =
    a.id()!=b.id() && listOf("offer","name","day","period","spec","priceCents","category","location",
        "source","rating","note","comment","action").all{a.s(it)==b.s(it)}
