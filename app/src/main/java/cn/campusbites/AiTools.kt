package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.unit.dp
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

private val toolLabels=mapOf("search_meals" to "查找菜品","list_places" to "按店查找",
    "compare_meals" to "比较菜品","check_offer" to "核对供应","find_alternatives" to "寻找替代",
    "prepare_favorite" to "准备收藏","prepare_meal" to "准备记餐","show_results" to "整理候选")

internal fun aiToolScope(scope:MealScope,cfg:J):J =
    scope.copy(action="rank",previous="",seen=emptySet()).request().apply {
        pins.forEach { put(it,cfg.get(it)) }
    }

internal data class ToolResult(val scope:MealScope,val items:List<J>,val summary:String,val action:String)

// Validate the returned selection against the same snapshot. Only narrower constraints
// can pass; never copy a generated field, an account or a menu row into a mutation.
internal fun aiToolResult(reply:J,initial:MealScope,cfg:J,ceiling:Int,profile:J=J()):ToolResult {
    require(reply.opt("version")==1)
    val tools=reply.strings("tools")
    require(tools.isNotEmpty() && tools.all { it in toolLabels })
    val action=reply.s("action").ifEmpty { "choose" }
    require(action==when(tools.last()){
        "prepare_favorite"->"favorite"
        "prepare_meal"->"meal"
        else->"choose"
    })
    val s=reply.getJSONObject("scope")
    require(pins.all { cfg.has(it) && cfg.optLong(it)==s.optLong(it,-1) })
    require(s.s("campus")==initial.campus && s.s("day")==initial.day && s.s("period")==initial.period)
    require(s.opt("moneyVersion")==2 && !s.has("budget") && s.opt("budgetCents") is Int)
    val cents=s.i("budgetCents")
    require(cents in 1..minOf(ceiling,initial.limitCents?:50000))
    fun flag(key:String,old:Boolean):Boolean {
        if(!s.has(key) && !old)return false
        val now=s.opt(key) as? Boolean ?: error("invalid filter")
        require(now || !old)
        return now
    }
    fun tags(key:String,old:Set<String>,vocabulary:String):Set<String>{
        val values=s.strings(key).toSet()
        require(values.containsAll(old) && cfg.strings(vocabulary).containsAll(values))
        return values
    }
    val scope=initial.withLimit(cents).copy(action="rank",previous="",seen=emptySet(),
        exclude=tags("exclude",initial.exclude,"allergens"),softLikes=tags("softLikes",initial.softLikes,"tags"),
        avoidCategories=tags("avoidCategories",initial.avoidCategories,"categories"),
        yesterdayPlace=flag("yesterdayPlace",initial.yesterdayPlace),
        strict=flag("strict",initial.strict),light=flag("light",initial.light),yesterday=flag("yesterday",initial.yesterday))
    val rows=reply.rows()
    require(reply.getJSONArray("items").length()<=5 && rows.map { it.id() }.distinct().size==rows.size)
    require(action=="choose" || rows.size==1)
    val avoids=scope.exclude+profile.strings("avoids")
    rows.forEach { x->
        checkOffer(x,scope,true)
        require(x.s("kind")=="校内" && x.i("priceCents")<=cents && x.optLong("expiresAt")>cfg.optLong("server_time"))
        require(x.strings("knownFree").containsAll(avoids) && x.id() !in scope.skipped)
        val tags=x.strings("tags")
        if(scope.strict || profile.optBoolean("strictNoSpice"))require("不辣" in tags && "香辣" !in tags)
        if(scope.light)require("清淡" in tags)
        require(x.s("category") !in scope.avoidCategories && (scope.place.isNullOrBlank() || x.s("place")==scope.place))
    }
    val summary=buildList {
        add("¥"+yuan(cents)+" 以内")
        if(scope.light)add("清淡")
        if(scope.strict || profile.optBoolean("strictNoSpice"))add("严格不辣")
        if(avoids.isNotEmpty())add("避开"+avoids.joinToString("、"))
        if(scope.avoidCategories.isNotEmpty())add("不选"+scope.avoidCategories.joinToString("、"))
        if(scope.yesterday)add("排除昨天吃过的菜")
        if(scope.yesterdayPlace)add("排除昨天去过的店")
        val additional=scope.softLikes.filterNot {
            it=="清淡" && scope.light || it=="不辣" && (scope.strict || profile.optBoolean("strictNoSpice"))
        }
        if(additional.isNotEmpty())add("优先"+additional.joinToString("、"))
        if(!scope.place.isNullOrBlank())add(scope.place.placeText())
    }.joinToString(" · ")
    val comparison=if(rows.size!=2)"" else {
        val (a,b)=rows
        val same=a.s("spec").isNotBlank() && a.s("spec")==b.s("spec")
        val delta=a.i("priceCents")-b.i("priceCents")
        if(reply.has("differenceCents"))require(if(same)reply.opt("differenceCents")==delta else reply.isNull("differenceCents"))
        when {
            !same->"\n规格不同或未注明，单价不宜直接比较。"
            delta==0->"\n同规格，两道菜价格相同。"
            else->"\n同规格，"+(if(delta<0)a else b).s("name")+" 便宜 ¥"+yuan(kotlin.math.abs(delta))
        }
    }
    return ToolResult(scope,rows,tools.joinToString(" → "){toolLabels.getValue(it)}+"\n"+summary+comparison,action)
}

internal fun toolError(e:Exception):String=when {
    e is CloudError && e.code=="need_clarification"->"请说清每人的预算、想吃什么和必须避开的食材。有冲突的要求请保留一项。"
    e is CloudError && e.code=="check_personal_text"->"请删除个人信息后再试。"
    e is CloudError && e.status==429 && e.detail.optBoolean("exhausted")->"本次 AI 额度已用完，可改用手选。"
    e is CloudError && e.status==429->"请求较多，请稍后再试或改用手选。"
    e is CloudError && e.status==409->"餐次或菜单有变化，请回到选餐页刷新后再试。"
    e is java.net.SocketTimeoutException || e is CloudError && e.status==504->"等待超时，未自动重试。可修改原话或手选。"
    else->"暂时无法核实候选菜品，请重新描述或改用手选。"
}

@Composable
internal fun AiToolPanel(b:Bites,input:String,busy:Boolean,close:()->Unit,enabled:Boolean){
    if(!b.member)return
    val focus=LocalFocusManager.current
    val coroutine=rememberCoroutineScope()
    val scope=b.f
    val cfg=b.cfg
    val me=b.me
    val ceiling=b.rank.o("effective").limitCents() ?: scope.limitCents
    val ready=enabled && !busy && input.isNotBlank() && input.length<=200 && !privateMealInput(input)
    var dialog by remember(input,scope,cfg,me){mutableStateOf(false)}
    var waiting by remember{mutableStateOf(false)}
    var result by remember{mutableStateOf<ToolResult?>(null)}
    var error by remember{mutableStateOf("")}
    val cards=result
    Secondary("让 AI 直接选餐",Modifier.fillMaxWidth(),ready && !waiting){
        focus.clearFocus()
        result=null
        error=""
        dialog=true
    }
    if(!dialog)return
    fun send(){
        if(!dialog || waiting || !ready || !b.member || b.busy || result!=null || error.isNotEmpty())return
        waiting=true
        coroutine.launch {
            try{
                require(ceiling!=null)
                val body=obj("version" to 1,"consent" to true,"text" to input,
                    "requestId" to UUID.randomUUID().toString(),"scope" to aiToolScope(scope,cfg))
                val reply=b.background("/v2/ai/tools",body) ?: return@launch
                if(dialog && b.me===me && b.cfg===cfg && b.f==scope)
                    result=aiToolResult(reply,scope,cfg,ceiling,me.o("profile"))
            }catch(e:CancellationException){throw e}
            catch(e:Exception){error=toolError(e)}
            finally{waiting=false}
        }
    }
    fun select(x:J,route:Route){
        if(cards==null || !dialog || waiting || b.busy || !ready || b.me!==me || b.f!=scope || b.cfg!==cfg)return
        dialog=false
        close()
        b.change(cards.scope,trial=true,afterChange={
            when {
                b.f!=cards.scope || !b.member || b.me.s("uid")!=me.s("uid") ||
                    pins.any { cfg.optLong(it)!=b.cfg.optLong(it) } || x.id() in b.me.strings("blocked") ->
                    b.error="本餐信息有变化，请重新选餐。"
                route==Route.Favorite && x.id() in b.me.strings("favorites")->b.message="这道菜已收藏"
                route==Route.Home->b.choose(x)
                route==Route.Compare->b.compare(cards.items[0],cards.items[1])
                else->b.go(route,x)
            }
        })
    }
    AlertDialog(onDismissRequest={dialog=false},
        title={Text(when { waiting->"正在查询菜单…"; cards!=null->"本餐候选"; error.isNotEmpty()->"请核对要求"; else->"让 DeepSeek 直接选餐？" })},
        text={
            Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(10.dp)){
                when{
                    waiting->{
                        LinearProgressIndicator(Modifier.fillMaxWidth())
                        Text("已发送，离开后不显示结果。不会自动下单、收藏或记餐。",color=Muted)
                    }
                    error.isNotEmpty()->Text(error)
                    cards==null->{
                        Text("仅向 DeepSeek 发送这句话和必要的候选临时编号、价格及标签，不发送账号、历史或菜单原文。最多两次模型请求，按用量计费。请先去掉个人信息。")
                        Text(input,style=MaterialTheme.typography.bodyLarge)
                        Text("只查找和比较，选择、收藏与记餐都要你确认。",color=Muted)
                    }
                    else->{
                        Text(cards.summary)
                        if(cards.items.isEmpty())Text("本餐没有符合条件的菜，预算和忌口均未放宽。")
                        else Text("点选操作后按以上条件重新核对。收藏与记餐需再次确认。",color=Muted)
                        if(cards.items.size>=2)TextButton({select(cards.items[0],Route.Compare)}){Text("比较前两道")}
                        for(x in cards.items){
                            HorizontalDivider()
                            Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
                                x.optJSONObject("media")?.let{CloudPhoto(it,Modifier.size(70.dp))}
                                Column(Modifier.weight(1f)){
                                    Text(x.s("name")+"  "+x.money(),style=MaterialTheme.typography.titleMedium)
                                    Text(x.location(),color=Muted)
                                    if(x.s("spec").isNotBlank())Text(x.s("spec"),color=Muted)
                                }
                            }
                            Row {
                                TextButton({select(x,Route.Detail)}){Text("详情")}
                                val saved=x.id() in me.strings("favorites")
                                TextButton({select(x,Route.Favorite)},enabled=!saved){Text(if(saved)"已收藏" else "收藏")}
                                TextButton({select(x,Route.Eat)}){Text("去记餐")}
                            }
                            if(cards.action=="choose")Secondary("就吃这道",Modifier.fillMaxWidth()){select(x,Route.Home)}
                        }
                    }
                }
            }
        },
        confirmButton={if(cards==null && !waiting && error.isEmpty())TextButton(::send,enabled=ready){Text("同意并发送")}},
        dismissButton={TextButton({dialog=false}){Text(when{
            waiting->"不再等待"
            cards==null && error.isEmpty()->"取消"
            else->"返回修改"
        })}})
}
