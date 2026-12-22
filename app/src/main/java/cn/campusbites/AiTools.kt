package cn.campusbites

private val toolLabels=mapOf("search_meals" to "查找菜品","list_places" to "按店查找",
    "compare_meals" to "比较菜品","check_offer" to "核对供应","find_alternatives" to "寻找替代",
    "prepare_favorite" to "准备收藏","prepare_meal" to "准备记餐","show_results" to "整理候选")

internal fun aiToolScope(scope:MealScope,cfg:J):J =
    scope.copy(action="rank",previous="",seen=emptySet()).request().apply {
        pins.forEach { put(it,cfg.get(it)) }
    }

internal data class ToolResult(val scope:MealScope,val items:List<J>,val steps:List<String>,
    val conditions:String,val comparison:String,val action:String){
    val summary get()=steps.joinToString(" → ")+"\n"+conditions+comparison
}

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
    return ToolResult(scope,rows,tools.map { toolLabels.getValue(it) },summary,comparison,action)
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
