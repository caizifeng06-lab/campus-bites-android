package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import java.math.BigDecimal

private fun Bites.vocabulary():SpokenLexicon {
    val sites=cfg.strings("campuses").toSet()
    val places=sites.flatMap { site->
        val index=cfg.o("placeIdsByCampus").o(site)
        placesFor(site).flatMap { name->
            val ids=index.strings(name).filter(::validId).distinct()
            if(ids.isEmpty())listOf(SpokenPlace(name,site,null))
            else ids.map { SpokenPlace(name,site,it) }
        }
    }
    val aliases=cfg.o("synonyms")
    return SpokenLexicon(sites,cfg.strings("periods").toSet(),cfg.strings("tags").toSet(),
        cfg.strings("allergens").toSet(),cfg.strings("categories").toSet(),places,
        aliases.keys().asSequence().associateWith{aliases.s(it)})
}

internal fun spokenScope(initial:MealScope,intent:SpokenIntent):MealScope {
    val site=intent.campus ?: intent.place?.campus ?: initial.campus
    val period=intent.mealPeriod ?: initial.period
    val base=initial.enter(site,initial.day,period)
    val changed=initial.campus!=site || initial.period!=period
    val prepared=when {
        intent.mode!=null -> base.exploring(intent.mode=="explore")
        changed -> base.exploring(base.explore)
        else -> base
    }
    return prepared.copy(
        budget=intent.budgetMaxCents?.div(100) ?: base.budget,
        place=intent.place?.name ?: base.place,
        light=base.light || intent.light,strict=base.strict || intent.strict,
        yesterday=base.yesterday || intent.excludeYesterday,
        yesterdayPlace=base.yesterdayPlace || intent.excludeYesterdayPlace,
        exclude=base.exclude+intent.mustAvoid,avoidCategories=base.avoidCategories+intent.avoidCategories,
        softLikes=base.softLikes+intent.softLikes,action="rank",previous="",seen=emptySet())
}

internal fun spokenWarning(draft:MealScope,member:Boolean,count:Int,unknown:Int,strictProfile:Boolean):String?=when {
    (draft.yesterday || draft.yesterdayPlace) && !member ->
        "游客无法读取昨天的记录。请先登录，或取消排除昨天。"
    (draft.yesterday || draft.yesterdayPlace) && count<=0 ->
        "昨天没有就餐记录，无法判断哪些需要排除。请取消相应条件或改用手选。"
    draft.yesterdayPlace && unknown>0 ->
        "昨天有 "+unknown+" 餐无法核对门店，不能保证避开。请取消排除门店或改用手选。"
    (draft.strict || strictProfile) && "香辣" in draft.softLikes ->
        "不辣和偏好香辣冲突，请修改口味。档案限制始终有效。"
    else -> null
}

@Composable
fun SpokenDialog(b:Bites,close:()->Unit,onManual:(MealScope?)->Unit) {
    SpokenEditor(b,close,onManual){want->b.change(want,trial=true,keepDraft=true)}
}

@Composable
internal fun SpokenEditor(b:Bites,close:()->Unit,onManual:(MealScope?)->Unit,apply:(MealScope)->Unit) {
    key(b.epoch,b.f,b.cfg,b.me) {
        val lex=remember { b.vocabulary() }
        val original=b.f
        val profile=b.me.o("profile")
        val fixed=profile.strings("avoids").toSet()
        val fixedStrict=profile.optBoolean("strictNoSpice")
        val focus=LocalFocusManager.current
        var input by remember { mutableStateOf("") }
        var result by remember { mutableStateOf<SpokenIntent?>(null) }
        var draft by remember { mutableStateOf(original) }
        var amount by remember { mutableStateOf("") }
        var dismissed by remember { mutableStateOf(emptySet<Int>()) }
        var invalid by remember { mutableStateOf(false) }
        var submitted by remember { mutableStateOf(false) }
        val review=result
        val busy=b.busy
        val notes=review?.unresolved.orEmpty()
        val pending=notes.indices.filterNot { it in dismissed }
        val warning=spokenWarning(draft,b.member,b.rank.i("yesterdayRecords"),
            b.rank.o("effective").i("unknownYesterdayPlaces"),fixedStrict)
        val scroll=key(review){ rememberScrollState() }
        val ready=pending.isEmpty() && warning==null && validAmount(amount) && !busy
        Column(Modifier.fillMaxSize().imePadding()) {
            Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(scroll)
                .padding(horizontal=18.dp,vertical=8.dp),verticalArrangement=Arrangement.spacedBy(8.dp)) {
                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                    Text(if(review==null)"一句话选餐" else "核对本餐条件",Modifier.weight(1f).semantics{heading()},
                        style=MaterialTheme.typography.headlineSmall)
                    ProfileAction("取消",!busy,close)
                }
                if(review==null) {
                    Text("说说这餐想吃什么",style=MaterialTheme.typography.titleMedium)
                    OutlinedTextField(input,{input=it;invalid=false},Modifier.fillMaxWidth(),
                        enabled=!busy,label={Text("本餐要求")},minLines=2,maxLines=5,
                        placeholder={Text("例如：十五以内，清淡点，不要香菜")},
                        isError=input.length>SpokenRules.LIMIT,
                        supportingText={Text(if(input.length>SpokenRules.LIMIT)"请缩短到 200 字以内" else "在本机识别，原话不会上传。")})
                    Text("还可以说“不吃昨天吃过的”或“换口味”。确认后只调整这一餐。",color=Muted,
                        style=MaterialTheme.typography.bodySmall)
                    if(invalid)SpokenNotice("暂时无法识别。原条件没有变化，请重写或改用手选。")
                    Primary("识别条件",Modifier.fillMaxWidth(),!busy && input.isNotBlank() && input.length<=SpokenRules.LIMIT){
                        focus.clearFocus()
                        val answer=SpokenRules.checked(input,lex)
                        invalid=answer==null
                        if(answer!=null){
                            draft=spokenScope(original,answer)
                            amount=draft.budget?.toString().orEmpty()
                            dismissed=emptySet()
                            submitted=false
                            result=answer
                        }
                    }
                } else {
                    Text(input,style=MaterialTheme.typography.bodyMedium)
                    ProfileAction("修改原话",!busy){focus.clearFocus(); result=null}
                    if(submitted && !busy && b.error.isNotBlank())SpokenNotice("本餐条件未更新，可以重试或改用手选。")
                    if(warning!=null)SpokenNotice(warning)
                    for(i in pending) {
                        val q=notes[i]
                        val fragment=input.substring(q.span.start,q.span.end)
                        SpokenNotice("「"+fragment+"」"+q.reason)
                        ProfileAction("移除此项",!busy){dismissed=dismissed+i}
                    }
                    if(dismissed.isNotEmpty()){
                        Text("已移除未确定的内容，本次不会用于找菜。",style=MaterialTheme.typography.bodySmall,color=Muted)
                        ProfileAction("恢复待核对项",!busy){dismissed=emptySet()}
                    }
                    ChoiceLabel("本餐预算","按整元设置上限，跟随默认会优先使用常用预算。")
                    val cents=review.budgetMaxCents
                    if(cents!=null && cents%100!=0 && amount==(cents/100).toString()) {
                        val money=BigDecimal.valueOf(cents.toLong(),2).stripTrailingZeros().toPlainString()
                        SpokenNotice("识别上限 "+money+" 元。暂按更低的 "+amount+" 元筛选，请确认。")
                    }
                    ChoiceBudget(b.cfg,amount,true,!busy){
                        amount=it
                        draft=draft.copy(budget=it.toIntOrNull())
                        if(it.isNotEmpty() && validAmount(it))
                            dismissed=dismissed+pending.filter { n->notes[n].reason==SpokenRules.AMOUNT }
                    }
                    ChoiceLabel("和昨天比较")
                    ChoiceGroup {
                        ChoicePill("排除昨天吃过的菜",draft.yesterday,!busy){draft=draft.copy(yesterday=!draft.yesterday)}
                        ChoicePill("排除昨天去过的店",draft.yesterdayPlace,!busy){draft=draft.copy(yesterdayPlace=!draft.yesterdayPlace)}
                    }
                    ChoiceLabel("必须满足","忌口或配料不明的菜会被排除，请到窗口再确认。")
                    if(fixed.isNotEmpty() || fixedStrict) Text("档案中的忌口和严格不辣在这里不能取消。",
                        color=Muted,style=MaterialTheme.typography.bodySmall)
                    ChoiceGroup {
                        if("清淡" in lex.tags || draft.light)ChoicePill("清淡",draft.light,!busy){draft=draft.copy(light=!draft.light)}
                        if("不辣" in lex.tags || draft.strict || fixedStrict)
                            ChoicePill("只看已确认不辣",draft.strict || fixedStrict,!busy && !fixedStrict){
                                draft=draft.copy(strict=!draft.strict)
                            }
                    }
                    ChoiceLabel("避开食材")
                    ChoiceGroup {
                        (lex.allergens+draft.exclude+fixed).forEach { value->
                            ChoicePill(value,value in draft.exclude || value in fixed,!busy && value !in fixed){
                                draft=draft.copy(exclude=draft.exclude.toggleChoice(value))
                            }
                        }
                    }
                    ChoiceLabel("排除类别")
                    ChoiceGroup {
                        (lex.categories+draft.avoidCategories).forEach { value->
                            ChoicePill(value,value in draft.avoidCategories,!busy){
                                draft=draft.copy(avoidCategories=draft.avoidCategories.toggleChoice(value))
                            }
                        }
                    }
                    ChoiceLabel("口味偏好","优先推荐，不排除其他口味。")
                    ChoiceGroup {
                        ((lex.tags-setOf("清淡","不辣"))+draft.softLikes).forEach { value->
                            ChoicePill(value,value in draft.softLikes,!busy){draft=draft.copy(softLikes=draft.softLikes.toggleChoice(value))}
                        }
                    }
                    ChoiceLabel("推荐方式")
                    ChoiceGroup {
                        ChoicePill("熟悉模式",!draft.explore,!busy){draft=draft.exploring(false)}
                        ChoicePill("尝鲜模式",draft.explore,!busy){draft=draft.exploring(true)}
                    }
                    ChoiceLabel("校区与餐次")
                    ChoiceGroup {
                        lex.campuses.forEach { site->
                            ChoicePill(site,draft.campus==site,!busy){
                                if(site!=draft.campus)draft=draft.copy(campus=site,place=null)
                            }
                        }
                    }
                    ChoiceGroup {
                        lex.periods.forEach { period->
                            ChoicePill(period,draft.period==period,!busy){draft=draft.copy(period=period)}
                        }
                    }
                    ChoiceLabel("用餐地点","手选按名称筛选，同名店都可能出现。")
                    ChoicePlace(b.placesFor(draft.campus),draft.place,true,!busy){draft=draft.copy(place=it)}
                    if(original.campus!=draft.campus || original.period!=draft.period)
                        SpokenNotice("切换校区或餐次后会清空本餐跳过和已看记录。")
                }
                ProfileAction("改用手选",!busy){
                    // Never apply an ambiguous, unreviewed interpretation to the manual editor.
                    onManual(if(review!=null && ready)draft else null)
                }
            }
            if(review!=null){
                Column(Modifier.fillMaxWidth().heightIn(max=120.dp).verticalScroll(rememberScrollState())
                    .padding(horizontal=18.dp,vertical=8.dp)) {
                    Primary("按这些条件找",Modifier.fillMaxWidth(),ready){
                        if(!b.busy && ready) {
                            focus.clearFocus()
                            val switched=draft.campus!=original.campus || draft.period!=original.period
                            submitted=true
                            apply(draft.copy(skipped=if(switched)emptyList() else original.skipped,
                                lockTag=if(switched)"" else draft.lockTag,anchor=if(switched)"" else draft.anchor))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SpokenNotice(message:String){
    Text(message,Modifier.semantics{liveRegion=LiveRegionMode.Polite},style=MaterialTheme.typography.bodyMedium,
        color=MaterialTheme.colorScheme.error)
}
