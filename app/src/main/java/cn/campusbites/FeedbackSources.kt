package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.History
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

/** One signed-in snapshot. A saved feeling by itself is never an active preference. */
internal data class FeedbackSources(
    val active:List<J> = emptyList(),
    val latest:J? = null,
    val pendingCount:Int = 0,
    val blocked:Set<String> = emptySet(),
    val unmatched:Boolean = false
) {
    val oil get()=active.filter{it.s("action")=="以后少油"}

    fun withdrawal(row:J):J {
        require(row in active)
        return obj("mealId" to row.id(),"action" to "仅记录")
    }

    fun consequence(row:J):String {
        val left=active.count{ it.id()!=row.id() && it.s("action")==row.s("action") &&
            (row.s("action")=="以后少油" || it.s("offer")==row.s("offer")) }
        val reminder=when {
            row.s("action")=="只避开这道菜" && row.s("offer") in blocked -> "独立避雷仍会避开这道菜。"
            left==0 -> "将按其他条件重新推荐。"
            row.s("action")=="以后少油" -> "还有 $left 餐启用了少油偏好。"
            else -> "还有 $left 餐要求避开这道菜。"
        }
        return "保留就餐记录和感受。"+reminder
    }
}

internal fun Bites.needsFeedbackSnapshot(dest:Route)=dest==Route.Mine && member && rank.length()==0

internal fun latestFeeling(meals:List<J>,receipt:MealCompletion?):J? =
    meals.filter{row->listOf("note","rating","comment").any{row.s(it).isNotBlank()}}
        .maxWithOrNull(compareBy<J>{it.optLong("at")}.thenBy{it.id()==receipt?.meal})

internal fun Bites.feedbackSources():FeedbackSources {
    if(!member)return FeedbackSources()
    val meals=me.rows("meals").filter{it.id().isNotBlank()}.sortedByDescending{it.optLong("at")}
    val byId=meals.groupBy{it.id()}.mapValues{it.value.singleOrNull()}
    val effective=rank.o("effective")
    val oil=effective.strings("lessOilSources").toSet()
    val skipped=effective.rows("avoidedMealSources").groupBy{it.s("mealId")}
    val active=meals.filter{row->
        byId[row.id()]!=null && when(row.s("action")){
            "以后少油" -> row.id() in oil
            "只避开这道菜" -> row.s("offer").isNotBlank() &&
                skipped[row.id()]?.singleOrNull()?.s("offer")==row.s("offer")
            else -> false
        }
    }
    val last=latestFeeling(meals,completed)
    val saved=meals.count{it.s("action") in listOf("以后少油","只避开这道菜")}
    val suggestion=rank.o("feedbackSuggestion")
    val sources=suggestion.strings("sources")
    val threshold=suggestion.opt("threshold") as? Int ?: 0
    val target=suggestion.s("mealId")
    val valid=oil.isEmpty() && suggestion.s("action")=="以后少油" && target in sources &&
        byId[target]?.s("action") in listOf("","仅记录") &&
        suggestion.s("campus")==f.campus && cfg.has("config_version") &&
        suggestion.opt("config_version")==cfg.opt("config_version") &&
        threshold>0 && sources.size>=threshold && sources.toSet().size==sources.size &&
        sources.all{byId[it]?.s("note")=="太油"}
    return FeedbackSources(active,last,if(valid)sources.size else 0,me.strings("blocked").toSet(),saved!=active.size)
}

private fun J.sourceCaption()=listOf(s("day").ifBlank{"日期不明"},s("period"),
    s("location"),s("spec")).filter{it.isNotBlank()}.joinToString(" · ")

@Composable
private fun SourceTitle(label:String) {
    Text(label,Modifier.semantics{heading()},style=MaterialTheme.typography.titleSmall,color=Jade)
}

/** Reusable on the account page and in a dish explanation, scoped to its matching factors. */
@Composable
internal fun ActiveFeedback(b:Bites,sources:FeedbackSources,rows:List<J> = sources.active,
                            onSubmitted:()->Unit={}) {
    if(rows.isEmpty())return
    val ready=!b.busy && b.uncertain==null
    val owner=b.me
    val snapshot=b.rank
    var expanded by remember(owner,snapshot){mutableStateOf(false)}
    var target by remember(owner,snapshot){mutableStateOf<J?>(null)}
    SourceTitle("当前生效")
    val oilCount=rows.count{it.s("action")=="以后少油"}
    val summary=buildList {
        if(oilCount>0)add("以后少油 · $oilCount 餐")
        val avoid=rows.size-oilCount
        if(avoid>0)add("避开指定菜 · $avoid 餐")
    }
    Text(summary.joinToString("　"),style=MaterialTheme.typography.titleMedium)
    Secondary(if(expanded)"收起生效记录" else "查看生效记录",enabled=ready){expanded=!expanded}
    if(expanded){
        rows.forEach{row->
            HorizontalDivider(color=DividerA)
            Text(row.sourceCaption(),color=Muted,style=MaterialTheme.typography.bodySmall)
            Text(row.s("name")+" · "+row.s("action"),style=MaterialTheme.typography.titleMedium)
            Secondary("仅撤回推荐调整",enabled=ready){target=row}
        }
    }
    target?.let{row->
        AlertDialog(onDismissRequest={target=null},
            title={Text("仅撤回这餐的推荐调整？",style=MaterialTheme.typography.titleLarge)},
            text={Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(6.dp)){
                Text(row.s("name")+" · "+row.s("action"),style=MaterialTheme.typography.titleMedium)
                Text(row.sourceCaption(),color=Muted,style=MaterialTheme.typography.bodySmall)
                Text(sources.consequence(row))
            }},
            confirmButton={TextButton(enabled=ready,onClick={
                target=null
                if(b.me===owner && b.rank===snapshot && !b.busy && b.uncertain==null){
                    onSubmitted()
                    b.save("feedback",sources.withdrawal(row),"已撤回这餐的推荐调整",b.route)
                }
            }){Text("确认撤回")}},
            dismissButton={TextButton(onClick={target=null}){Text("取消")}})
    }
}

@Composable
internal fun FeedbackCard(b:Bites) {
    val sources=b.feedbackSources()
    val ready=!b.busy && b.uncertain==null
    val last=sources.latest
    Text("反馈如何影响推荐",Modifier.semantics{heading()},style=MaterialTheme.typography.titleLarge)
    PlanCard {
        Column(verticalArrangement=Arrangement.spacedBy(6.dp)){
            ActiveFeedback(b,sources)
            sources.oil.firstOrNull()?.let{
                Text(lastEffect(it,b.rank),style=MaterialTheme.typography.bodyMedium,color=Muted)
            }
            if(sources.unmatched)Text("部分调整还需刷新核对。",style=MaterialTheme.typography.bodySmall,color=Muted)
            if(sources.pendingCount>0){
                SourceTitle("待本人确认")
                Text("以后少油 · "+sources.pendingCount+" 餐标了太油",style=MaterialTheme.typography.titleMedium)
                Text("确认前不会调整推荐。",style=MaterialTheme.typography.bodySmall,color=Muted)
                Secondary("查看建议",enabled=ready){b.go(Route.Feedback)}
            }
            if(last!=null) {
                if(sources.active.isNotEmpty() || sources.pendingCount>0)HorizontalDivider(color=DividerA)
                SourceTitle("最近感受")
                Text(listOf(last.s("name"),last.s("note"),last.s("rating")).filter{it.isNotBlank()}.joinToString(" · "),
                    style=MaterialTheme.typography.titleMedium)
                Text(last.sourceCaption(),color=Muted,style=MaterialTheme.typography.bodySmall)
                if(last.s("action") in listOf("","仅记录"))
                    Text("仅记录，未调整偏好。",style=MaterialTheme.typography.bodyMedium,color=Muted)
                else if(last in sources.active)Text(last.s("action"),style=MaterialTheme.typography.bodyMedium,color=Muted)
                Secondary("编辑并试算",Modifier.fillMaxWidth(),ready){b.open(Target(Route.Records,id=last.id()))}
            }else if(sources.active.isEmpty() && !sources.unmatched){
                Text("这顿吃得怎么样？",style=MaterialTheme.typography.titleMedium)
                Text("吃过后记下感受，再决定是否调整推荐。",style=MaterialTheme.typography.bodyMedium,color=Muted)
                Secondary("查看用餐记录",Modifier.fillMaxWidth(),ready){b.go(Route.Records)}
            }
            if(last!=null || sources.active.isNotEmpty() || sources.unmatched)
                AccountLine("查看来源与撤回",Icons.Outlined.History,enabled=ready){b.go(Route.Feedback)}
        }
    }
}
