package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp

@Composable
private fun AnswerAction(label:String,enabled:Boolean,action:()->Unit) {
    OutlinedButton(action,Modifier.sizeIn(minWidth=48.dp,minHeight=48.dp),enabled=enabled,
        border=BorderStroke(1.dp,DividerA),shape=RoundedCornerShape(14.dp),
        colors=ButtonDefaults.outlinedButtonColors(containerColor=Color.White,contentColor=Spice),
        contentPadding=PaddingValues(horizontal=10.dp,vertical=6.dp)){
        Text(label,style=MaterialTheme.typography.titleSmall)
    }
}

@Composable
internal fun AiResponse(preview:AiPreview,me:J,enabled:Boolean,select:(J,Route)->Unit,
                        ask:(String)->Unit,openEntry:()->Unit){
    val turn=preview.turn
    val text=turn?.answer
    val cards=preview.result
    var showCards by remember { mutableStateOf(false) }
    var showHistory by remember { mutableStateOf(false) }
    if(turn!=null && text!=null){
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp)){
            AiSpark(Modifier.padding(top=2.dp).size(19.dp))
            Text(text,Modifier.weight(1f).semantics{liveRegion=LiveRegionMode.Polite},
                style=MaterialTheme.typography.bodyLarge)
        }
        if(turn.focusOnly)return
        turn.entry?.let { entry->
            if(entry.orderImport)Text("进入报表后点「识别美团订单」。",color=Muted,
                style=MaterialTheme.typography.bodySmall)
            Primary("打开"+entry.route.title,Modifier.fillMaxWidth(),enabled,openEntry)
        }
        if(cards!=null && cards.items.isNotEmpty() && turn.entry==null){
            FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                AnswerAction(if(showCards)"收起菜品" else "查看刚才的菜品",enabled){showCards=!showCards}
                AnswerAction("换一批",enabled){ask("换一批")}
            }
        }
    }
    if(cards!=null && (text==null || showCards)){
        AiAnswer(cards,me,enabled,select,if(text==null && preview.turn!=null)ask else null)
    }
    if(preview.history.isNotEmpty()){
        AnswerAction(if(showHistory)"收起对话" else "之前的对话",enabled){showHistory=!showHistory}
        if(showHistory)preview.history.asReversed().forEach{exchange->
            HorizontalDivider()
            Text(exchange.question,style=MaterialTheme.typography.titleSmall)
            Text(exchange.answer,style=MaterialTheme.typography.bodyMedium,color=Muted)
        }
    }
}

@Composable
private fun AiAnswer(cards:ToolResult,me:J,enabled:Boolean,select:(J,Route)->Unit,follow:((String)->Unit)?){
    val rows=cards.items
    val title=when{
        cards.places && rows.isEmpty()->"本餐没有符合条件的餐厅"
        cards.places->"为你找到 ${rows.size} 家餐厅"
        rows.isEmpty()->"本餐没有符合条件的菜"
        cards.action=="meal"->"已为你准备好记餐，确认后才会保存"
        cards.action=="favorite"->"确认一下，要收藏这道菜吗？"
        cards.comparison.isNotBlank()->cards.comparison.trim()
        else->"为你找到 ${rows.size} 道菜"
    }
    Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(6.dp)){
        FlowRow(horizontalArrangement=Arrangement.spacedBy(12.dp)){
            cards.steps.forEach{step->
                Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(4.dp)){
                    Icon(Icons.Outlined.CheckCircle,null,Modifier.size(16.dp),tint=Jade)
                    Text(step,style=MaterialTheme.typography.labelMedium,color=Muted)
                }
            }
        }
        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
            AiSpark(Modifier.size(19.dp))
            Text(title,Modifier.semantics{liveRegion=LiveRegionMode.Polite},style=MaterialTheme.typography.titleMedium)
        }
        Text(cards.conditions,color=Muted,style=MaterialTheme.typography.bodySmall)
        if(follow!=null && rows.isNotEmpty()){
            FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                listOf("为什么推荐这些？","换一批").forEach{label->
                    AnswerAction(label,enabled){follow(label)}
                }
                if(rows.size>=2 && !cards.places)AnswerAction("比较前两道",enabled){select(rows[0],Route.Compare)}
            }
        }
        if(rows.isEmpty())Text("预算和忌口均已保留。可以换个口味再问我。")
    }
    rows.forEachIndexed { i,x->
        val media=x.authorizedPhoto(photoTime(x.optJSONObject("media")))
        val saved=x.id() in me.strings("favorites")
        val shape=RoundedCornerShape(18.dp)
        Column(Modifier.fillMaxWidth().background(Color.White,shape)
            .border(1.dp,Color(0xFFF1E4DD),shape).padding(10.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
            if(cards.places){
                Text(x.s("place").placeText(),style=MaterialTheme.typography.titleMedium)
                x.optJSONObject("placeRatingSummary")?.let{rating->
                    Text("店铺 "+rating.ratingLabel(),style=MaterialTheme.typography.bodySmall,color=Muted)
                }
                Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)){
                    if(media!=null)CloudPhoto(media,Modifier.size(76.dp))
                    Column(Modifier.weight(1f)){
                        Text(x.s("name"),style=MaterialTheme.typography.titleSmall)
                        val window=listOf(x.s("floor"),x.s("stall")).filter{it.isNotBlank()}.joinToString(" · ")
                        if(window.isNotBlank())Text(window,color=Muted,style=MaterialTheme.typography.bodySmall)
                    }
                    Text("¥"+yuan(x.i("priceCents")),style=MaterialTheme.typography.titleMedium,color=Jade)
                }
                FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                    AnswerAction("代表菜详情",enabled){select(x,Route.Detail)}
                    Button({select(x,Route.Discover)},enabled=enabled){Text("进店看菜单")}
                }
                return@Column
            }
            if(i==0 && media!=null)CloudPhoto(media,Modifier.fillMaxWidth().height(124.dp))
            Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)){
                if(i>0 && media!=null)CloudPhoto(media,Modifier.size(70.dp))
                Column(Modifier.weight(1f)){
                    Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
                        Text(x.s("name"),Modifier.weight(1f),style=MaterialTheme.typography.titleMedium)
                        Text("¥"+yuan(x.i("priceCents")),style=MaterialTheme.typography.titleMedium,color=Jade)
                    }
                    Text(listOf(x.location(),x.s("spec")).filter{it.isNotBlank()}.joinToString(" · "),
                        color=Muted,style=MaterialTheme.typography.bodySmall)
                }
            }
            FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                AnswerAction("详情",enabled){select(x,Route.Detail)}
                if(cards.action=="choose"){
                    AnswerAction(if(saved)"已收藏" else "收藏",enabled && !saved){select(x,Route.Favorite)}
                    AnswerAction("去记餐",enabled){select(x,Route.Eat)}
                    Button({select(x,Route.Home)},enabled=enabled){Text("就吃这道")}
                }else if(cards.action=="meal"){
                    Button({select(x,Route.Eat)},enabled=enabled){Text("去记餐")}
                }else{
                    Button({select(x,Route.Favorite)},enabled=enabled && !saved){Text(if(saved)"已收藏" else "收藏")}
                }
            }
        }
    }
    if(follow==null && rows.size>=2 && !cards.places)Secondary("比较前两道",Modifier.fillMaxWidth(),enabled){select(rows[0],Route.Compare)}
}
