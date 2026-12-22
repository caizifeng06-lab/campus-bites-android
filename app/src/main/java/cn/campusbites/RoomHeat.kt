package cn.campusbites

import android.content.ActivityNotFoundException
import android.content.Intent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

internal fun roomCode(raw:String):String? = shareCode("rooms",raw)

internal fun roomContext(scope:MealScope,cfg:J):J =
    scope.copy(action="rank",seen=emptySet(),previous="").request().apply{
        pins.forEach{put(it,cfg.get(it))}
    }

/** Recheck my current conditions before showing, proposing or confirming a shared place.
 * Joining and editing use the previously verified private preview ticket instead. */
internal fun roomRequest(op:String,body:J,scope:MealScope,cfg:J):J=body.apply{
    if(op in setOf("resume","poll","propose","confirm"))put("context",roomContext(scope,cfg))
}

internal fun roomParticipation(preview:J,ids:Set<String>):J =
    obj("ticket" to preview.s("ticket"),"placeIds" to ids.sorted())

private fun J.sameMeal(scope:MealScope)=s("campus")==scope.campus &&
    s("day")==scope.day && s("period")==scope.period

private fun J.placeLabel(peers:List<J>)=s("place").placeText()+
    if(peers.count{it.s("place")==s("place")}>1)" · "+s("placeId").take(6) else ""

private fun validatePersonal(data:J,b:Bites){
    checkPins(b.cfg,data)
    if(!data.sameMeal(b.f))throw CloudError(409,"room_scope")
    val places=data.rows("places")
    check(places.map{it.s("placeId")}.distinct().size==places.size)
    for(place in places){
        check(validId(place.s("placeId")) && place.rows().isNotEmpty())
        for(food in place.rows()){
            checkOffer(food,b.f,true)
            check(food.s("placeId")==place.s("placeId") && food.s("place")==place.s("place") &&
                food.optLong("expiresAt")>data.optLong("server_time"))
        }
    }
}

private class RoomSession(val b:Bites,val scope:CoroutineScope) {
    var live by mutableStateOf(J())
    var preview by mutableStateOf(J())
    var picked by mutableStateOf(emptySet<String>())
    var joining by mutableStateOf(b.target.id)
    var seats by mutableIntStateOf(2)
    var waiting by mutableStateOf(false)
    var error by mutableStateOf("")
    var invitation by mutableStateOf(false)
    var exit by mutableStateOf(false)
    val active get()=live.s("code").isNotBlank()
    val editing get()=preview.has("ticket")
    val available get()=!waiting && !b.busy
    val scopeMatches get()=live.sameMeal(b.f) && pins.all{live.optLong(it)==b.cfg.optLong(it)}

    private suspend fun request(op:String,body:J=J()):J =
        b.background("/v2/rooms/"+op,roomRequest(op,body,b.f,b.cfg))?:throw CancellationException()

    private fun execute(action:suspend ()->Unit){
        if(waiting)return
        waiting=true
        error=""
        scope.launch {
            try{action()}
            catch(e:CancellationException){throw e}
            catch(e:Exception){
                error=when((e as? CloudError)?.code){
                    "room_unavailable"->"房间已结束或邀请码无效，请核对后重试。"
                    "room_full"->"房间已满，请联系发起人。"
                    "active_room"->"你已在另一间房，请先回到原房间。"
                    "room_changed"->"房间有变化，请刷新后重新确认。"
                    "room_scope"->"校区或餐次不同，请先回选餐页调整。"
                    "preview_expired"->"地点预览已过期，请重新核对。"
                    "changed"->"菜单或条件已变化，请刷新菜单后重新核对。"
                    else->"暂时无法核对房间，请重新读取。"
                }
            }finally{waiting=false}
        }
    }

    private fun accept(result:J){
        if(result.s("state")!="closed"){
            check(roomCode(result.s("code"))==result.s("code") && result.i("version")>0)
            if(active)check(live.s("code")==result.s("code") && live.i("version")<=result.i("version"))
            if(result.sameMeal(b.f) && pins.all{result.optLong(it)==b.cfg.optLong(it)})validatePersonal(result,b)
        }
        live=result
    }

    private suspend fun draft(){
        val data=request("preview",obj("context" to roomContext(b.f,b.cfg)))
        validatePersonal(data,b)
        check(data.s("ticket").isNotBlank())
        preview=data
        val allowed=data.rows("places").map{it.s("placeId")}.toSet()
        picked=if(active)live.strings("accepted").intersect(allowed)
               else setOfNotNull(b.chosen?.s("placeId")).intersect(allowed)
    }

    fun read()=execute{
        preview=J()
        exit=false
        invitation=false
        accept(request("resume"))
        if(!active)draft()
    }
    fun edit()=execute{draft()}
    fun tick(){
        if(active && error.isEmpty() && !waiting)execute{
            val updated=request("poll",obj("code" to live.s("code")))
            accept(updated)
        }
    }
    fun send(op:String,place:String?=null)=execute{
        val body=if(editing)roomParticipation(preview,picked) else J()
        when(op){
            "create"->body.put("capacity",seats)
            "join"->body.put("code",roomCode(joining)!!)
            else->{
                body.put("code",live.s("code")).put("version",live.i("version"))
                if(place!=null)body.put("placeId",place)
            }
        }
        val reply=request(op,body)
        accept(reply)
        preview=J()
        exit=false
        joining=""
        if(!active)draft()
    }
    fun choose(id:String)=execute{
        val last=live
        val check=request("poll",obj("code" to last.s("code")))
        accept(check)
        if(last.i("version")!=live.i("version") || live.s("state")!="agreed" || !scopeMatches)
            throw CloudError(409,"room_changed")
        val food=live.rows("places").single{it.s("placeId")==live.s("proposal")}.rows().single{it.id()==id}
        if(!b.busy && b.route==Route.Room)b.choose(food)
    }
}

@Composable
private fun Note(text:String){
    Text(text,color=Muted,style=MaterialTheme.typography.bodySmall)
}

@Composable
private fun FoodLine(food:J){
    Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)){
        RecallThumbnail(food,food.id(),68.dp)
        Column(Modifier.weight(1f)){
            Text(food.s("name")+" · "+food.money(),style=MaterialTheme.typography.titleMedium)
            Note(listOf(food.s("stall"),food.s("spec"),food.strings("reasons").firstOrNull().orEmpty())
                .filter{it.isNotBlank()}.joinToString(" · "))
        }
    }
}

@Composable
private fun RoomDraft(s:RoomSession){
    val places=s.preview.rows("places")
    val ready=s.available && s.picked.isNotEmpty()
    if(!s.active){
        OutlinedTextField(s.joining,{s.joining=it},Modifier.fillMaxWidth(),
            enabled=s.available,maxLines=4,label={Text("有邀请？填房间码或链接")})
        if(s.joining.isBlank()){
            ChoiceLabel("用餐人数 · 包含自己")
            ChoiceGroup{
                for(n in 2..6)ChoicePill("$n 人",s.seats==n,s.available){s.seats=n}
            }
        }else if(roomCode(s.joining)==null)Note("请只粘贴一间房的完整邀请、链接或 8 位房间码。")
    }
    ChoiceLabel("我能去的食堂","按本餐和档案筛选。对方只看到共同地点和自己的菜。")
    if(places.isEmpty())Note("这餐暂无合规菜，可回选餐页调整条件后再进来。")
    else{
        ChoiceGroup{
            for(p in places){
                val key=p.s("placeId")
                ChoicePill(p.placeLabel(places),key in s.picked,s.available){
                    s.picked=s.picked.toggleChoice(key)
                }
            }
        }
        Note("已选 "+s.picked.size+" 处 · 房间最多保留 15 分钟，离线 3 分钟会退出。")
        when{
            s.active->Primary("更新可去地点",enabled=ready){s.send("update")}
            s.joining.isNotBlank()->Primary("加入房间",enabled=ready && roomCode(s.joining)!=null){s.send("join")}
            else->Primary("创建房间",enabled=ready){s.send("create")}
        }
        for(p in places.filter{it.s("placeId") in s.picked}){
            ChoiceLabel(p.placeLabel(places)+" · 仅你可见")
            FoodLine(p.rows().first())
        }
    }
    if(s.active)Secondary("取消修改",enabled=s.available){s.preview=J()}
}

@Composable
private fun Invitation(s:RoomSession){
    val context=LocalContext.current
    val code=s.live.s("code")
    val link=shareText("rooms",code)
    Text("房间码 "+code,style=MaterialTheme.typography.titleLarge)
    Secondary("复制邀请",enabled=s.available){copyShare(context,"rooms",code);s.b.message="已复制邀请"}
    Secondary("预览邀请",enabled=s.available){s.invitation=true}
    if(s.invitation)AlertDialog(onDismissRequest={s.invitation=false},title={Text("仅发给认识的同学")},
        text={Text("凭码可加入，链接到期失效。将分享以下内容\n\n"+link)},
        confirmButton={Primary("系统分享"){
            val intent=Intent(Intent.ACTION_SEND).apply{type="text/plain";putExtra(Intent.EXTRA_TEXT,link)}
            try{context.startActivity(Intent.createChooser(intent,"邀请一起吃"))}
            catch(e:ActivityNotFoundException){s.b.error="没有分享应用，可口头告知房间码"}
            s.invitation=false
        }},dismissButton={Secondary("取消"){s.invitation=false}})
}

@Composable
private fun RoomLive(s:RoomSession){
    val r=s.live
    val state=r.s("state")
    val members=r.i("members")
    val places=r.rows("places")
    val host=r.optBoolean("owner")
    val title=if(host)"取消房间" else "退出房间"
    val stamp=stampTime(r.optLong("expiresAt"),s.b.cfg)
    Text("$members / "+r.i("capacity")+" 人 · "+stamp+" 到期",style=MaterialTheme.typography.titleMedium)
    if(host && state=="waiting")Invitation(s)
    if(r.s("notice") in setOf("leave","offline","rejected"))
        Note(if(r.s("notice")=="rejected")"提议已撤销，请重新选地点。" else "有人离开，原提议已失效。")
    when{
        !s.scopeMatches->{
            Note("房间为 "+r.s("campus")+" · "+r.s("period")+"。请先刷新菜单或回选餐页切换到同一餐。")
            Secondary("刷新菜单",enabled=s.available){s.b.refresh()}
        }
        state=="changed"->Note(if(r.optBoolean("needsUpdate"))"条件或供应有变化，请重新核对可去地点。" else
            "正在等待其他人重新核对地点。")
        state=="waiting"->Note("等大家到齐后再选食堂。离线 3 分钟会退出，发起人退出将结束房间。")
        state=="empty"->Note("暂时没有共同食堂。各自调整可去地点，也可以单独选。")
        else->{
            val selected=r.s("proposal")
            Text(if(state=="agreed")"全员已确认" else "$members 人都有合适的菜",
                style=MaterialTheme.typography.titleMedium)
            if(selected.isNotEmpty())Note("已确认 "+r.i("confirmed")+" / $members 人")
            else Note("优先照顾每个人的匹配程度。下面仅展示你自己的菜和价格。")
            for(p in places.filter{selected.isEmpty() || it.s("placeId")==selected}){
                ChoiceLabel(p.placeLabel(places))
                for(food in p.rows()){
                    FoodLine(food)
                    if(state=="agreed")Secondary("我选"+food.s("name"),enabled=s.available){s.choose(food.id())}
                }
                if(state=="ready")Primary("提议去这里",enabled=s.available){s.send("propose",p.s("placeId"))}
                if(state=="proposed" && !r.optBoolean("mineConfirmed"))
                    Primary("确认这个地点",enabled=s.available){s.send("confirm")}
                if(state=="proposed" && r.optBoolean("mineConfirmed"))Note("我已确认，等待其他人。")
                if(selected.isNotEmpty())Secondary(if(r.optBoolean("mineConfirmed"))"撤回确认" else "换个地点",
                    enabled=s.available){s.send("reject")}
            }
        }
    }
    ChoiceGroup{
        if(s.scopeMatches)Secondary(if(r.optBoolean("needsUpdate"))"按新条件核对地点" else "修改可去地点",enabled=s.available){s.edit()}
        Secondary("刷新房间",enabled=s.available){s.read()}
        Secondary(title,enabled=s.available){s.exit=true}
    }
    if(s.exit)AlertDialog(onDismissRequest={s.exit=false},title={Text(title+"？")},
        text={Text(if(host)"所有人都将退出，原房间码立即失效。" else "此前的提议和其他人的确认都会重置。")},
        confirmButton={Primary("确认"+title,enabled=s.available){s.send(if(host)"cancel" else "leave")}},
        dismissButton={Secondary("暂不"){s.exit=false}})
}

@Composable
fun RoomPage(b:Bites){
    key(b.epoch,b.target.id,b.cfg,b.f){
        val scope=rememberCoroutineScope()
        val s=remember{RoomSession(b,scope)}
        val view=LocalView.current
        LaunchedEffect(s){
            s.read()
            while(true){
                delay(5000)
                if(view.hasWindowFocus() && !b.busy && !s.exit && !s.invitation)s.tick()
            }
        }
        BackHandler(s.active && s.editing){if(s.available)s.preview=J()}
        key(s.active,s.editing,s.error.isNotBlank()){
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
                verticalArrangement=Arrangement.spacedBy(10.dp)){
                Text(b.f.campus+" · "+b.f.day+" · "+b.f.period,style=MaterialTheme.typography.titleMedium)
                when{
                    s.error.isNotBlank()->{
                        Text(s.error)
                        Secondary("重新读取",enabled=s.available){s.read()}
                        Secondary("刷新菜单",enabled=s.available){b.refresh()}
                    }
                    s.editing->RoomDraft(s)
                    s.active->RoomLive(s)
                    else->Note("正在核对可去的食堂…")
                }
                Note("校区、餐次和条件跟随选餐页。调整后请重新进入。一起吃不会自动记餐。")
                Secondary("单独选餐",enabled=!b.busy){b.go(Route.Home)}
            }
        }
    }
}

/** Detail visits are optional. Never send an offer for an anonymous or opted-out visit. */
@Composable
fun HeatVisit(b:Bites,item:J){
    LaunchedEffect(b.epoch,item.id()){
        if(!b.member || item.s("kind")!="校内" || item.s("campus")!=b.f.campus ||
            !validId(item.s("windowId")) || !validId(item.id()))return@LaunchedEffect
        try{
            val consent=b.background("/v2/heat/settings",J())?.o("consent")?:return@LaunchedEffect
            if(consent.opt("views")==true && consent.i("version")>0){
                b.background("/v2/heat/visit",obj("campus" to item.s("campus"),"offer" to item.id(),
                    "version" to consent.i("version")))
            }
        }catch(e:CancellationException){throw e}
        catch(_:CloudError){ /* No retry or queued event after a failed or revoked visit. */ }
    }
}

private fun heatLevel(value:Any?,min:Int):Int{
    val threshold=min.coerceAtLeast(5).toLong()
    val count=value as? Int ?: return 0
    return when{
        count<threshold->0
        count<2*threshold->1
        count<4*threshold->2
        else->3
    }
}

internal fun heatText(value:Any?,min:Int):String=when(heatLevel(value,min)){
    1->"$value 人 · 有记录"
    2->"$value 人 · 较多"
    3->"$value 人 · 更多"
    else->"样本不足"
}

@Composable
internal fun WindowHeat(row:J,min:Int){
    Column(verticalArrangement=Arrangement.spacedBy(5.dp)){
        Text(row.s("stall"),style=MaterialTheme.typography.titleMedium)
        for((name,key) in listOf("浏览" to "views24h","吃过" to "consentedToday")){
            val count=row.opt(key)
            val gray=when(heatLevel(count,min)){
                3->Color(0xFFD0D2D6)
                2->Color(0xFFE1E3E6)
                1->Color(0xFFF1F2F3)
                else->Color.White
            }
            Text(name+" · "+heatText(count,min),Modifier.fillMaxWidth()
                .background(gray,RoundedCornerShape(10.dp)).padding(10.dp),color=Ink,
                style=MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
fun HeatPage(b:Bites){
    val campus=b.f.campus
    key(b.epoch,campus,b.target.id,b.cfg){
        var place by remember{mutableStateOf(b.target.id)}
        var page by remember{mutableStateOf(J())}
        var pending by remember{mutableStateOf(false)}
        var issue by remember{mutableStateOf("")}
        var expanded by remember{mutableStateOf(false)}
        val scope=rememberCoroutineScope()
        fun load(changes:J?=null){
            if(pending)return
            pending=true
            issue=""
            scope.launch{
                try{
                    val submission=changes?.let{b.background("/v2/heat/consent",it)?:return@launch}
                    val req=obj("campus" to campus)
                    if(place.isNotBlank())req.put("placeId",place)
                    val next=b.background("/v2/heat/read",req)?:return@launch
                    check(next.s("campus")==campus && (place.isBlank() || next.s("placeId")==place))
                    check(next.i("threshold")>=5 && next.optLong("updatedAt")>0)
                    val settings=next.o("consent")
                    check(settings.opt("views") is Boolean && settings.opt("meals") is Boolean &&
                          settings.opt("version") is Int)
                    if(submission!=null)check(submission.o("consent").i("version")==settings.i("version"))
                    page=next
                    place=next.s("placeId")
                }catch(e:CancellationException){throw e}
                catch(e:Exception){
                    issue=when((e as? CloudError)?.code){
                        "unknown_place"->"此地点没有本校区窗口数据。"
                        "consent_changed"->"统计授权已变化，请重新读取。"
                        else->"暂时无法核对热度和授权，重新读取后再操作。"
                    }
                    page=J()
                }finally{pending=false}
            }
        }
        LaunchedEffect(campus){load()}
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
                verticalArrangement=Arrangement.spacedBy(10.dp)){
            if(issue.isNotBlank()){
                Text(issue)
                Secondary("重新读取"){load()}
                Secondary("查看其他食堂"){place="";load()}
                return@Column
            }
            if(pending || !page.has("consent")){
                Note("正在核对统计与授权…")
                return@Column
            }
            val places=page.rows("places")
            val selected=places.firstOrNull{it.s("placeId")==place}
            val min=page.i("threshold")
            Text(campus+" · "+(selected?.placeLabel(places)?:"暂未收录食堂"),
                style=MaterialTheme.typography.titleLarge)
            Note("浏览按近 24 小时打开菜品详情统计，吃过按今天自愿确认的当餐记录统计。每个窗口每人只计一次。")
            Note(page.s("day")+" · "+stampTime(page.optLong("updatedAt"),b.cfg)+" 更新 · 不代表排队、销量或营业状态。")
            ChoiceGroup{
                Secondary(if(expanded)"收起列表" else "切换食堂"){expanded=!expanded}
                Secondary("刷新热度"){load()}
            }
            if(expanded)ChoiceGroup{
                for(p in places)ChoicePill(p.placeLabel(places),place==p.s("placeId")){
                    place=p.s("placeId")
                    expanded=false
                    load()
                }
            }
            val settings=page.o("consent")
            val enabledViews=settings.optBoolean("views")
            val enabledMeals=settings.optBoolean("meals")
            Note("自愿参与 · 仅统计开启后的行为。关闭会移除对应样本，不影响私人记录。")
            ChoiceGroup{
                for((label,views) in listOf("浏览" to true,"吃过" to false)){
                    val on=if(views)enabledViews else enabledMeals
                    Secondary((if(on)"撤回" else "允许")+label+"统计"){
                        load(obj("views" to if(views)!enabledViews else enabledViews,
                            "meals" to if(views)enabledMeals else !enabledMeals,
                            "version" to settings.i("version")))
                    }
                }
            }
            Note("少于 $min 人隐藏人数 · 有记录 $min 人起 · 较多 "+(2*min)+" 人起 · 更多 "+(4*min)+" 人起")
            if(page.rows().isEmpty())Note("暂无可区分的窗口，无法统计。")
            for(row in page.rows())WindowHeat(row,min)
        }
    }
}
