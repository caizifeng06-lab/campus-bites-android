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
import java.util.UUID
import kotlinx.coroutines.launch
import kotlinx.coroutines.CancellationException


// A null answer resumes typing after an AI sign-in, never a reviewed or submitted meal.
internal data class SpokenReturn(val input:String,val answer:SpokenIntent?,val draft:MealScope,val dismissed:Set<Int>)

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
    return prepared.withLimit(intent.budgetMaxCents ?: base.limitCents).copy(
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
internal fun SpokenEditor(b:Bites,close:()->Unit,onManual:(MealScope?)->Unit,
                          suggest:suspend (J)->J?={b.background("/v2/ai/meal",it)},apply:(MealScope)->Unit) {
    key(b.epoch,b.f,b.cfg,b.me) {
        val lex=remember { b.vocabulary() }
        val original=b.f
        val profile=b.me.o("profile")
        val fixed=profile.strings("avoids").toSet()
        val fixedStrict=profile.optBoolean("strictNoSpice")
        val focus=LocalFocusManager.current
        val resume=remember { b.spokenReturn }
        var input by remember { mutableStateOf(resume?.input.orEmpty()) }
        var result by remember { mutableStateOf(resume?.answer) }
        val dayChanged=resume!=null && resume.draft.day!=original.day
        var draft by remember {
            val restored=resume?.draft ?: original
            mutableStateOf(if(dayChanged)restored.copy(day=original.day,seen=emptySet(),
                skipped=emptyList(),previous="",action="rank",lockTag="",anchor="") else restored)
        }
        var amount by remember { mutableStateOf(resume?.draft?.limitCents?.let(::yuan).orEmpty()) }
        var dismissed by remember { mutableStateOf(resume?.dismissed.orEmpty()) }
        var invalid by remember { mutableStateOf(false) }
        var submitted by remember { mutableStateOf(false) }
        val review=result
        val ai=b.cfg.o("mealAssistant")
        val canAssist=ai.i("version")==1 && ai.optBoolean("text") && ai.s("provider")=="DeepSeek"
        var consenting by remember{mutableStateOf(false)}
        var consulting by remember{mutableStateOf(false)}
        var assistance by remember{mutableStateOf("")}
        var confirmTaste by remember{mutableStateOf<String?>(null)}
        val coroutine=rememberCoroutineScope()
        val busy=b.busy || consulting
        fun interpret(remote:J?=null){
            focus.clearFocus()
            val local=SpokenRules.checked(input,lex)
            invalid=local==null
            if(local==null)return
            val merged=remote?.let{mergeAi(local,it,lex,input)}?.takeUnless {
                (fixedStrict || original.strict) && "香辣" in it.softLikes ||
                    it.strict && "香辣" in original.softLikes
            }
            val proposed=tasteConfirmation(input,local,merged)
            confirmTaste=proposed
            val answer=if(proposed!=null && merged!=null)merged.copy(softLikes=merged.softLikes-proposed)
                else merged?:local
            assistance=when {
                remote==null || (proposed!=null && answer==local) -> ""
                proposed!=null -> assistantSummary(local,answer)
                else -> assistantSummary(local,merged)
            }
            draft=spokenScope(original,answer)
            amount=draft.limitCents?.let(::yuan).orEmpty()
            dismissed=emptySet()
            submitted=false
            result=answer
        }
        if(consenting && canAssist && b.member) MealConsent(input,{consenting=false}){
                if(!consenting || consulting || b.busy || privateMealInput(input))return@MealConsent
                consenting=false
                val payload=obj("text" to input,"consent" to true,"version" to 1,"requestId" to UUID.randomUUID().toString())
                consulting=true
                coroutine.launch {
                    try{
                        val reply=suggest(payload)?:return@launch
                        require(reply.i("version")==1)
                        interpret(reply.getJSONObject("draft"))
                    }catch(e:CancellationException){throw e}
                    catch(e:Exception){interpret();assistance=assistantFailure(e)}
                    finally{consulting=false}
                }
        }
        val notes=review?.unresolved.orEmpty()
        val pending=notes.indices.filterNot { it in dismissed }
        val warning=spokenWarning(draft,b.member,b.rank.i("yesterdayRecords"),
            b.rank.o("effective").i("unknownYesterdayPlaces"),fixedStrict)
        val scroll=key(review){ rememberScrollState() }
        val ready=pending.isEmpty() && warning==null && validAmount(amount) && !busy
        LaunchedEffect(resume,b.member,b.busy) {
            if(resume!=null && !b.busy && b.spokenReturn===resume){
                b.spokenReturn=null
                if(resume.answer!=null && b.member && ready && !dayChanged && draft.day==original.day){
                    submitted=true
                    apply(draft.copy(seen=emptySet(),skipped=emptyList(),previous="",action="rank"))
                }
            }
        }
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
                        supportingText={Text(if(input.length>SpokenRules.LIMIT)"请缩短到 200 字以内" else "默认在本机识别。")})
                    if(canAssist && ai.i("toolsVersion")==1){
                        if(input.isBlank())ProfileAction("试试：十五元以内，清淡点，帮我比较两道菜",!busy){
                            input="十五元以内，清淡点，帮我比较两道菜"
                            invalid=false
                        }
                        else Text("AI 可以直接查菜单、比价格，或帮你准备收藏和记餐。",color=Muted,
                                style=MaterialTheme.typography.bodySmall)
                    }else Text("还可以说“不吃昨天吃过的”或“换口味”。确认后只调整这一餐。",color=Muted,
                        style=MaterialTheme.typography.bodySmall)
                    if(invalid)SpokenNotice("暂时无法识别。原条件没有变化，请重写或改用手选。")
                    Primary("识别条件",Modifier.fillMaxWidth(),!busy && input.isNotBlank() && input.length<=SpokenRules.LIMIT){
                        interpret()
                    }
                    if(canAssist){
                        val blocked=privateMealInput(input)
                        if(ai.i("toolsVersion")==1)AiToolPanel(b,input,busy,close,b.member && !blocked)
                        if(!b.member) {
                            Secondary(if(ai.i("toolsVersion")==1)"登录后让 AI 选餐" else "登录后用 AI 辅助理解",Modifier.fillMaxWidth(),
                                !busy && !blocked && input.length<=SpokenRules.LIMIT) {
                                focus.clearFocus()
                                b.signInForMeal(SpokenReturn(input,null,original,emptySet()))
                            }
                        } else Secondary(if(consulting)"正在理解…" else "用 AI 辅助理解",Modifier.fillMaxWidth(),
                            !busy && !blocked && input.isNotBlank() && input.length<=SpokenRules.LIMIT){
                            focus.clearFocus()
                            consenting=true
                        }
                        if(blocked)SpokenNotice("请先去掉个人信息，或直接使用本机识别。")
                    }
                } else {
                    if(dayChanged)SpokenNotice("日期已变，已按今天更新。请核对餐次和昨天的记录后继续。")
                    if(assistance.isNotBlank())Text(assistance,style=MaterialTheme.typography.bodySmall,color=Muted)
                    Text(input,style=MaterialTheme.typography.bodyMedium)
                    ProfileAction("修改原话",!busy){focus.clearFocus(); result=null}
                    if(submitted && !busy && b.error.isNotBlank())SpokenNotice("本餐条件未更新，可以重试或改用手选。")
                    if(warning!=null)SpokenNotice(warning)
                    if(draft.yesterday || draft.yesterdayPlace){
                        if(!b.member)Primary("登录并继续",Modifier.fillMaxWidth(),!busy && pending.isEmpty() && validAmount(amount)){
                            b.signInForMeal(SpokenReturn(input,review,draft,dismissed))
                        }
                        if(warning!=null)ProfileAction("这次不排除昨天",!busy){
                            draft=draft.copy(yesterday=false,yesterdayPlace=false)
                        }
                    }
                    for(i in pending) {
                        val q=notes[i]
                        val fragment=input.substring(q.span.start,q.span.end)
                        val proposed=confirmTaste
                        if(proposed!=null) {
                            Text("DeepSeek 把「$fragment」理解为偏好$proposed。符合你的意思吗？")
                            fun choose(accept:Boolean) {
                                if(accept)draft=draft.copy(softLikes=draft.softLikes+proposed)
                                confirmTaste=null
                                result=review.copy(unresolved=emptyList())
                            }
                            ProfileAction("确认优先"+proposed,!busy){choose(true)}
                            ProfileAction("不用这项建议",!busy){choose(false)}
                            continue
                        }
                        val group=Regex("([两二三四五六七八九0-9]+个?人|一共|总价)").containsMatchIn(input)
                        SpokenNotice("「"+fragment+"」"+if(group)"这是总价还是人均？请改写为每个人的预算。" else q.reason)
                        if(!group){
                            val found=lex.allergens.filter{it in fragment}
                            if(found.isNotEmpty())ProfileAction("避开"+found.joinToString("、"),!busy){
                                draft=draft.copy(exclude=draft.exclude+found)
                            }
                        }
                        ProfileAction("移除此项",!busy){dismissed=dismissed+i}
                    }
                    if(dismissed.isNotEmpty()){
                        Text("已移除未确定的内容，本次不会用于找菜。",style=MaterialTheme.typography.bodySmall,color=Muted)
                        ProfileAction("恢复待核对项",!busy){dismissed=emptySet()}
                    }
                    ChoiceLabel("本餐预算","跟随默认时优先使用常用预算。")
                    ChoiceBudget(b.cfg,amount,true,!busy){
                        amount=it
                        draft=draft.withLimit(parseFen(it))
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
                            val switched=dayChanged || draft.campus!=original.campus || draft.period!=original.period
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

@Composable
private fun MealConsent(sentence:String,cancel:()->Unit,send:()->Unit){
    AlertDialog(onDismissRequest=cancel,
        title={Text("让 DeepSeek 帮你理解这句话？")},
        text={Text("仅发送以下本餐要求，可能产生 API 费用。请去掉姓名和联系方式。不会附带账号、订单或历史。AI 只补充选餐条件，预算和忌口由你确认。\n\n"+sentence,
            Modifier.verticalScroll(rememberScrollState()))},
        confirmButton={TextButton(send){Text("同意并发送")}},
        dismissButton={TextButton(cancel){Text("取消")}})
}
