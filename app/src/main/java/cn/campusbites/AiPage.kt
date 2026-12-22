package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

internal data class AiExchange(val question:String,val answer:String)

/** Only the latest verified cards are actionable. History is display-only and stays in memory. */
internal class AiPreview(val text:String,val result:ToolResult?,private val cfg:J,private val me:J,
                         private val scope:MealScope,val turn:AiConversation?,val history:List<AiExchange>){
    fun current(b:Bites)=b.cfg===cfg && b.me===me && b.f==scope && b.member
    fun rebound(b:Bites)=AiPreview(text,result,b.cfg,b.me,b.f,turn,history)
    fun recap()=AiExchange(text,turn?.answer ?: result?.items.orEmpty().joinToString("、"){it.s("name")}
        .ifEmpty{"当时没有符合条件的菜"})
}

private fun Bites.aiEnabled()=cfg.o("mealAssistant").run{
    i("version")==1 && i("toolsVersion")==1 && optBoolean("text") && s("provider")=="DeepSeek"
}

@Composable
internal fun AiPage(b:Bites,send:suspend (J)->J?={b.background("/v2/ai/tools",it)}){
    key(b.epoch,b.me.s("uid"),b.f.campus,b.f.period,b.f.day){AiThread(b,send)}
}

@Composable
private fun AiThread(b:Bites,send:suspend (J)->J?){
    val cfg=b.cfg
    val scope=b.f
    val me=b.me
    val focus=LocalFocusManager.current
    val coroutine=rememberCoroutineScope()
    val resume=remember { b.spokenReturn }
    var input by remember { mutableStateOf(resume?.input.orEmpty()) }
    LaunchedEffect(resume){if(b.spokenReturn===resume)b.spokenReturn=null}
    val chat=cfg.o("mealAssistant").opt("conversationVersion")==1
    var approved by remember(me.s("uid"),chat){mutableStateOf(false)}
    var confirm by remember(cfg,me,scope){mutableStateOf(false)}
    var last by remember {mutableStateOf(b.aiPreview?.takeIf { it.current(b) }?.text.orEmpty())}
    var preview by remember {mutableStateOf(b.aiPreview?.takeIf { it.current(b) })}
    var error by remember {mutableStateOf("")}
    var running by remember {mutableStateOf<Job?>(null)}
    var sequence by remember {mutableIntStateOf(0)}
    val waiting=running!=null
    val enabled=b.aiEnabled()
    val ceiling=listOfNotNull(b.rank.o("effective").limitCents(),scope.limitCents).minOrNull()
    val limits=buildList{
        ceiling?.let{add("¥"+yuan(it)+" 以内")}
        val profile=me.o("profile")
        val avoids=scope.exclude+profile.strings("avoids")
        if(avoids.isNotEmpty())add("避开"+avoids.joinToString("、"))
        if(scope.strict || profile.optBoolean("strictNoSpice"))add("严格不辣")
        if(scope.light)add("清淡")
        if(scope.yesterday)add("排除昨天吃过的菜")
        if(scope.yesterdayPlace)add("排除昨天去过的店")
        if(scope.avoidCategories.isNotEmpty())add("不选"+scope.avoidCategories.joinToString("、"))
        scope.place?.takeIf { it.isNotBlank() }?.let { add(it.placeText()) }
        if(scope.softLikes.isNotEmpty())add("优先"+scope.softLikes.joinToString("、"))
    }.joinToString(" · ")
    val scroll=rememberScrollState()
    val current=preview?.takeIf { it.current(b) }
    val cards=current?.result
    val problem=when{
        input.length>200->"请缩短到 200 字以内"
        privateMealInput(input)->"请先删去个人信息"
        else->""
    }
    fun stop(){
        sequence++
        running?.cancel()
        running=null
    }
    fun reset(){
        stop()
        input=""
        last=""
        b.aiPreview=null
        preview=null
        error=""
        approved=false
        focus.clearFocus()
    }
    fun ask(text:String){
        val sentence=text.trim()
        if(!enabled || b.busy || running!=null || sentence.isEmpty() || text.length>200 || privateMealInput(text))return
        focus.clearFocus()
        input=sentence
        if(!b.member){
            b.signInForMeal(SpokenReturn(sentence,null,scope,emptySet()))
            return
        }
        if(!approved){confirm=true;return}
        val ticket=++sequence
        last=sentence
        error=""
        val task=coroutine.launch(start=kotlinx.coroutines.CoroutineStart.LAZY){
            try{
                requireNotNull(ceiling)
                val body=obj("version" to 1,"consent" to true,"text" to sentence,
                    "requestId" to UUID.randomUUID().toString(),"scope" to aiToolScope(scope,cfg))
                if(chat)body.put("conversation",obj("version" to 1).apply{
                    current?.turn?.let{put("previous",it.id)}
                })
                val reply=send(body) ?: error("session expired")
                if(ticket!=sequence)return@launch
                val turn=if(chat)aiConversation(reply) else null
                val result=if(turn?.answer!=null)cards else aiToolResult(reply,scope,cfg,ceiling,me.o("profile"))
                val history=if(chat && current!=null)(current.history+current.recap()).takeLast(4) else emptyList()
                val answer=AiPreview(sentence,result,cfg,me,scope,turn,history)
                if(answer.current(b)){
                    preview=answer
                    b.aiPreview=answer
                    input=""
                }else error="菜单或本餐条件变了，请重新发送。"
            }catch(e:CancellationException){throw e}
            catch(e:Exception){
                if(ticket==sequence){
                    if(e is CloudError && e.status==409 && e.code=="context_expired"){
                        approved=false
                        preview=null
                        b.aiPreview=null
                    }
                    error=toolError(e)
                }
            }
            finally{if(ticket==sequence)running=null}
        }
        running=task
        task.start()
    }
    fun select(x:J,route:Route){
        if(current==null || cards==null || b.busy || waiting || !current.current(b) || !enabled)return
        focus.clearFocus()
        if(route==Route.Discover){
            val placeId=x.s("placeId")
            if(cards.places && validId(placeId) && x in cards.items){
                b.discovery=DiscoveryState().apply{enter(placeId)}
                b.go(Route.Discover)
            }
            return
        }
        b.change(cards.scope,trial=true,keepDraft=true,afterChange={
            when{
                b.f!=cards.scope || !b.member || b.me.s("uid")!=me.s("uid") ||
                    b.me.i("revision")!=me.i("revision") || pins.any { cfg.optLong(it)!=b.cfg.optLong(it) } ||
                    x.id() in b.me.strings("blocked") -> b.error="本餐信息有变化，请重新选餐。"
                route==Route.Favorite && x.id() in b.me.strings("favorites")->b.message="这道菜已收藏"
                route==Route.Home->b.choose(x)
                else->{
                    b.aiPreview=current.rebound(b)
                    if(route==Route.Compare)b.compare(cards.items[0],cards.items[1]) else b.go(route,x)
                }
            }
        })
    }
    fun openEntry(){
        if(current==null)return
        val entry=current.turn?.entry ?:return
        if(b.busy || waiting || !current.current(b) || !enabled)return
        focus.clearFocus()
        if(entry.route==Route.Discover)b.discovery=DiscoveryState()
        b.go(entry.route)
    }
    fun cancel(){
        stop()
        error="已停止等待，原话已保留。已发送的请求仍可能计费。"
    }
    BackHandler(waiting){cancel()}
    LaunchedEffect(sequence){scroll.scrollTo(0)}
    if(confirm)AlertDialog(onDismissRequest={confirm=false},containerColor=Color.White,
        title={Text(if(chat)"和 DeepSeek 对话？" else "用 DeepSeek 帮你选餐？",style=MaterialTheme.typography.headlineSmall)},
        text={Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(12.dp)){
            Text(input,Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(14.dp)).padding(14.dp))
            Text(if(chat)"DeepSeek 会看到你这次的输入、近期提问，以及少量候选的公开菜名、价格、口味标签、商家和评分。请删去个人信息。"
                else "DeepSeek 会收到你发送的每句话、候选临时编号、价格和口味标签。请删去个人信息。")
            Text("每句话最多调用两次，按用量计费。不会附带账号、订单或长期口味档案。收藏和记餐仍由你确认。",color=Muted)
        }},
        confirmButton={TextButton({
            if(confirm && !b.busy && b.member && b.cfg===cfg && b.me===me && b.f==scope){
                confirm=false
                approved=true
                ask(input)
            }
        },enabled=!b.busy){Text("同意并发送")}},
        dismissButton={TextButton({confirm=false}){Text("取消")}})
    Column(Modifier.fillMaxSize().background(Brush.verticalGradient(
        0f to Color(0xFFFFEDE5),.37f to Color(0xFFFFFCFA),.8f to Color.White))) {
        Row(Modifier.fillMaxWidth().padding(start=18.dp,end=8.dp,top=4.dp),verticalAlignment=Alignment.CenterVertically){
            AiSpark(Modifier.size(24.dp),Color(0xFFE44A30))
            Spacer(Modifier.width(7.dp))
            Text("食间 AI",Modifier.semantics{heading()},style=MaterialTheme.typography.headlineSmall)
            Spacer(Modifier.weight(1f))
            Text(listOf(scope.campus,scope.period).filter{it.isNotBlank()}.joinToString(" · "),
                color=Muted,style=MaterialTheme.typography.labelMedium)
            IconButton(::reset,enabled=!b.busy && !waiting){Icon(Icons.Outlined.AddComment,"新对话",Modifier.size(21.dp))}
        }
        BoxWithConstraints(Modifier.fillMaxWidth().weight(1f)){
            val height=maxHeight
            val initial=last.isEmpty() && enabled
            Column(Modifier.fillMaxWidth().verticalScroll(scroll).heightIn(min=height)
                .padding(horizontal=18.dp,vertical=10.dp),
                verticalArrangement=if(initial)Arrangement.Center else Arrangement.spacedBy(12.dp)){
                when{
                    !enabled->{
                        Text("AI 选餐暂时不可用",style=MaterialTheme.typography.titleMedium)
                        Text("你可以先按预算和口味自己选，或稍后刷新。",color=Muted)
                        Secondary("刷新",enabled=!b.busy){b.refresh()}
                        Primary("去选餐"){b.go(Route.Home)}
                    }
                    initial->AiWelcome(height>=490.dp,!b.busy && !confirm,limits,ceiling,::ask)
                    else->{
                        Row(Modifier.align(Alignment.End),verticalAlignment=Alignment.CenterVertically){
                            if(!waiting && input.isEmpty() && current?.turn?.focusOnly!=true)IconButton({input=last},enabled=!b.busy){
                                Icon(Icons.Outlined.Edit,"修改原话",Modifier.size(18.dp),tint=Muted)
                            }
                            Text(last,Modifier.background(Color(0xFFFFE2D6),RoundedCornerShape(18.dp,18.dp,4.dp,18.dp))
                                .padding(horizontal=15.dp,vertical=11.dp))
                        }
                        when{
                            waiting->{
                                Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
                                    AiSpark(Modifier.size(20.dp))
                                    Text("AI 正在思考…",Modifier.semantics{liveRegion=LiveRegionMode.Polite},
                                        style=MaterialTheme.typography.titleMedium)
                                }
                                LinearProgressIndicator(Modifier.fillMaxWidth())
                                TextButton(::cancel){Text("停止等待")}
                            }
                            current!=null && error.isEmpty()->key(current){
                                AiResponse(current,me,!b.busy,::select,::ask,::openEntry)
                            }
                            else->{
                                Text(error.ifEmpty{"菜单或本餐条件变了，请重新核对。"},
                                    Modifier.semantics{liveRegion=LiveRegionMode.Polite},color=Jade)
                                TextButton({b.go(Route.Home)}){Text("去手选")}
                            }
                        }
                    }
                }
            }
        }
        if(enabled){
            val hint=when{
                problem.isNotBlank()->problem
                !b.member->"登录后可使用 AI，原话会为你保留"
                waiting->"收藏和记餐都需要你确认"
                approved && chat->"可以继续追问，也可以换个口味 · DeepSeek"
                else->"由 DeepSeek 提供支持 · 请勿输入个人信息"
            }
            AiComposer(if(waiting)"" else input,{input=it},hint,!waiting && !b.busy && !confirm,
                input.isNotBlank() && problem.isEmpty()){ask(input)}
        }
    }
}

@Composable
private fun AiWelcome(tall:Boolean,enabled:Boolean,limits:String,ceiling:Int?,ask:(String)->Unit){
    Column(Modifier.widthIn(max=440.dp).fillMaxWidth(),horizontalAlignment=Alignment.CenterHorizontally){
        if(tall)AiMascot(Modifier.size(154.dp))
        Text("今天想吃点什么？",style=MaterialTheme.typography.headlineLarge,textAlign=TextAlign.Center)
        Spacer(Modifier.height(6.dp))
        Text("告诉我预算和口味，我来查菜单、比价格",color=Muted,
            style=MaterialTheme.typography.bodyMedium,textAlign=TextAlign.Center)
        if(limits.isNotEmpty()){
            Spacer(Modifier.height(8.dp))
            Text("本餐 "+limits,style=MaterialTheme.typography.bodySmall,color=Jade,textAlign=TextAlign.Center)
        }
        Spacer(Modifier.height(if(tall)22.dp else 12.dp))
        val example=if(ceiling!=null && ceiling<1500)yuan(ceiling)+" 元以内，清淡点" else "十五元以内，清淡点"
        listOf(Icons.Outlined.RamenDining to example,
            Icons.Outlined.Balance to "帮我比较两道清淡的菜",
            Icons.Outlined.Storefront to "按食堂找，每家推荐一道").forEach{(icon,label)->
            Row(Modifier.fillMaxWidth().padding(vertical=5.dp).clip(RoundedCornerShape(16.dp))
                .background(Color(0xFFFFF2EC)).clickable(enabled=enabled,role=Role.Button){ask(label)}
                .heightIn(min=56.dp).padding(horizontal=16.dp,vertical=9.dp),
                verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)){
                Icon(icon,null,Modifier.size(22.dp),tint=Jade)
                Text(label,Modifier.weight(1f),style=MaterialTheme.typography.titleSmall)
                Icon(Icons.Outlined.NorthEast,null,Modifier.size(18.dp),tint=Jade)
            }
        }
        Spacer(Modifier.height(if(tall)46.dp else 4.dp))
    }
}

@Composable
private fun AiComposer(input:String,edit:(String)->Unit,hint:String,enabled:Boolean,valid:Boolean,send:()->Unit){
    val shape=RoundedCornerShape(28.dp)
    Column(Modifier.fillMaxWidth().padding(horizontal=16.dp,vertical=10.dp),
        horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(6.dp)){
        Text(hint,color=if(!valid && input.isNotBlank())Jade else Muted,
            style=MaterialTheme.typography.labelSmall,textAlign=TextAlign.Center)
        Row(Modifier.fillMaxWidth().background(Color.White,shape).border(1.dp,Color(0xFFE2D4CC),shape)
            .padding(start=18.dp,end=4.dp,top=4.dp,bottom=4.dp),verticalAlignment=Alignment.CenterVertically){
            BasicTextField(input,edit,Modifier.weight(1f).heightIn(min=48.dp).semantics{contentDescription="选餐要求"},
                enabled=enabled,textStyle=MaterialTheme.typography.bodyLarge.copy(color=Ink),maxLines=3,
                cursorBrush=SolidColor(Jade),keyboardOptions=KeyboardOptions(imeAction=ImeAction.Send,autoCorrectEnabled=false),
                keyboardActions=KeyboardActions(onSend={if(enabled && valid)send()}),
                decorationBox={inner->Box(contentAlignment=Alignment.CenterStart){
                    if(input.isEmpty())Text("想吃什么，直接问我",color=Muted)
                    inner()
                }})
            IconButton(send,enabled=enabled && valid){
                Box(Modifier.size(40.dp).background(if(enabled && valid)Jade else Color(0xFFFFE6DB), CircleShape),
                    contentAlignment=Alignment.Center){
                    Icon(Icons.Outlined.ArrowUpward,"发送给 AI",Modifier.size(24.dp),tint=if(enabled && valid)Color.White else Jade)
                }
            }
        }
    }
}
