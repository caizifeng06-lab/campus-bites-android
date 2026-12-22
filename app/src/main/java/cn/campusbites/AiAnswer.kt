package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp

@Composable
internal fun AiAnswer(cards:ToolResult,me:J,enabled:Boolean,select:(J,Route)->Unit){
    val rows=cards.items
    val title=when{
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
        if(rows.isEmpty())Text("预算和忌口均已保留。可以换个口味再问我。")
    }
    rows.forEachIndexed { i,x->
        val media=x.authorizedPhoto(photoTime(x.optJSONObject("media")))
        val saved=x.id() in me.strings("favorites")
        val shape=RoundedCornerShape(18.dp)
        Column(Modifier.fillMaxWidth().background(Color.White,shape)
            .border(1.dp,Color(0xFFF1E4DD),shape).padding(10.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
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
                TextButton({select(x,Route.Detail)},enabled=enabled){Text("详情")}
                if(cards.action=="choose"){
                    TextButton({select(x,Route.Favorite)},enabled=enabled && !saved){Text(if(saved)"已收藏" else "收藏")}
                    TextButton({select(x,Route.Eat)},enabled=enabled){Text("去记餐")}
                    Button({select(x,Route.Home)},enabled=enabled){Text("就吃这道")}
                }else if(cards.action=="meal"){
                    Button({select(x,Route.Eat)},enabled=enabled){Text("去记餐")}
                }else{
                    Button({select(x,Route.Favorite)},enabled=enabled && !saved){Text(if(saved)"已收藏" else "收藏")}
                }
            }
        }
    }
    if(rows.size>=2)Secondary("比较前两道",Modifier.fillMaxWidth(),enabled){select(rows[0],Route.Compare)}
}
