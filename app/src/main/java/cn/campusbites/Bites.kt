package cn.campusbites

import androidx.compose.foundation.ScrollState
import androidx.compose.runtime.*
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import java.util.UUID
import kotlinx.coroutines.*

val tabs=listOf(Route.Home,Route.Discover,Route.Records,Route.Mine)
private fun CloudError.messageForUi()=when(code){
    "anonymous"->"公开服务异常，请稍后重试"
    "upgrade"->"需要更新应用才能继续"
    "stale_snapshot"->"云端返回了旧数据，请重试"
    "bad_username"->"账号请使用 3–24 位小写字母、数字或下划线"
    "bad_password"->"请输入 8–128 位有效密码"
    "username_taken"->"账号已被使用"
    "login_failed"->"账号或密码错误"
    "invalid_response"->"服务返回的数据有误，请重试"
    "undo_conflict"->"相关内容已修改，无法撤销"
    "reconfirm_restriction"->"规则已更新，请核对忌口条件"
    "no_longer_eligible"->"当前条件不符 · "+detail.s("reason")
    else->when(status){
        400->"请检查输入内容后重试"
        401->"公开服务异常，请稍后重试"
        403->"无权执行此操作"
        404->"目标已移除，请重新选择"
        409->"内容已变更，请刷新核对"
        413->"内容过大，请精简后重试"
        429->"操作过于频繁，请稍后重试"
        503->"服务暂不可用，请稍后重试"
        0->"无法连接，请检查网络后重试"
        else->"服务异常，请稍后重试"
    }
}
data class Write(val resource:String,val payload:J,val success:String,val next:Route?,val afterMeal:MealScope?=null,val selection:J?=null)

class Bites:ViewModel(){
    var gate by mutableStateOf(Gate.Welcome)
    var busy by mutableStateOf(false)
    var pending by mutableStateOf<Target?>(null)
    private var session:String?=null
    // Catalog and media are global. Configuration versions belong to a campus.
    private val configRevisions=mutableMapOf<String,Long>()
    private var sequence=0
    var epoch by mutableIntStateOf(0)
    var error by mutableStateOf("")
    var message by mutableStateOf("")
    var signout by mutableStateOf("")
    var failed by mutableStateOf(false)
    var cfg by mutableStateOf(J())
    var me by mutableStateOf(J())
    var f by mutableStateOf(MealScope())
    var rank by mutableStateOf(J())
    var menu by mutableStateOf(emptyList<J>())
    var comparison by mutableStateOf(J())
    var stack by mutableStateOf(listOf(Target(Route.Home)))
    val target get()=stack.last()
    val route get()=target.route
    val member get()=me.s("uid").isNotEmpty()
    val tab get()=tabs.indexOf(stack.first().route).coerceAtLeast(0)
    private val positions=mutableMapOf<Route,ScrollState>()
    fun scroll()=positions.getOrPut(route){ScrollState(0)}
    var undoId by mutableStateOf("")
    var uncertain by mutableStateOf<Write?>(null)
    var discovery by mutableStateOf(DiscoveryState())
    var chosen by mutableStateOf<J?>(null)
    var priorTrial by mutableStateOf<MealScope?>(null)
        private set
    val places get()=cfg.strings("places")
    fun placesFor(campus:String)=cfg.o("placesByCampus").strings(campus)
    fun clearChoice(){chosen=null}
    private var returning=false
    private var entering=false
    private var registered=false
    var onboarding by mutableStateOf(false)
        private set
    // Never use a suspended scope until the service has identified the same account.
    private data class Resume(val owner:String,val scope:MealScope,val target:Target,val choice:J?,val receipt:Write?)
    private var interrupted:Resume?=null
    private var autoPeriod=true

    private fun <T> work(run:()->T,fail:(CloudError)->Unit={error=it.messageForUi()},done:(T)->Unit){
        if(busy)return
        busy=true
        message=""
        error=""
        val ticket=++sequence
        viewModelScope.launch {
            try {
                val value=withContext(Dispatchers.IO){run()}
                if(ticket==sequence){busy=false;done(value)}
            }catch(ex:CancellationException){throw ex}
            catch(ex:Exception){
                if(ticket!=sequence)return@launch
                busy=false
                val e=ex as? CloudError?:CloudError(0,"invalid_response")
                if(e.status==401 && session!=null) expireSession() else fail(e)
            }
        }
    }

    private fun expireSession(){
        val resume=if(member) Resume(me.s("uid"),f,target,chosen,uncertain) else null
        reset()
        interrupted=resume
        gate=Gate.Login
        error="会话已过期，请重新登录"
    }

    internal suspend fun directory(body:J):J {
        val key=session
        val current=epoch
        return try{
            val reply=withContext(Dispatchers.IO){CloudApi.call("/v2/directory",body,key)}
            if(current!=epoch || session!=key)throw CloudError(0,"superseded")
            checkPins(cfg,reply)
            reply
        }catch(e:CloudError){
            if(e.status==401 && key!=null && current==epoch && key==session)expireSession()
            throw e
        }
    }

    fun auth(register:Boolean=false){
        if(busy)return
        error=""
        signout=""
        gate=if(register) Gate.Register else Gate.Login
    }
    fun cancel(){
        if(busy){ sequence++;busy=false }
        interrupted=null
        gate=if(returning) Gate.App else Gate.Welcome
        returning=false
        pending=null
        error=""
    }
    private fun reset(){
        sequence++
        priorTrial=null
        busy=false
        session=null
        configRevisions.clear()
        interrupted=null
        entering=false
        registered=false
        onboarding=false
        returning=false
        pending=null
        autoPeriod=true
        clearChoice()
        discovery=DiscoveryState()
        failed=false
        cfg=J();me=J();f=MealScope();rank=J();menu=emptyList();comparison=J()
        signout="";message="";error="";undoId="";uncertain=null
        stack=listOf(Target(Route.Home))
        positions.clear()
        gate=Gate.Welcome
        epoch++
        CloudApi.clear()
    }
    fun logout(){
        val key=session
        reset()
        if(key!=null) {
            signout="已清除当前会话，正在通知服务端"
            val ticket=epoch
            viewModelScope.launch {
                val sent=withContext(Dispatchers.IO){runCatching{CloudApi.call("/v1/logout",J(),key)}.isSuccess}
                if(ticket==epoch && gate==Gate.Welcome)
                    signout=if(sent)"已安全退出" else "已退出，服务端暂未确认撤销"
            }
        }
    }
    internal fun accept(p:Snapshot){
        checkPins(p.cfg,p.cfg)
        val campus=p.scope.campus
        val next=p.cfg.optLong("config_version")
        if(next < (configRevisions[campus] ?: 0L) ||
            p.cfg.optLong("catalog_version") < cfg.optLong("catalog_version") ||
            p.cfg.optLong("media_version") < cfg.optLong("media_version") ||
            (member && (p.me.s("uid") != me.s("uid") || p.me.i("revision") < me.i("revision"))))
            throw CloudError(409,"stale_snapshot")
        configRevisions[campus]=next
        if (cfg.optLong("media_version") != p.cfg.optLong("media_version")) CloudApi.clear()
        if(p.scope.campus!=f.campus || p.scope.day!=f.day || p.scope.period!=f.period){
            positions.clear()
            priorTrial=null
            clearChoice()
            discovery=DiscoveryState()
            comparison=J()
        }
        chosen?.let{old->
            if(old.id() in p.me.strings("blocked") || p.rank.rows().none{
                it.id()==old.id() && it.opt("revision")==old.opt("revision") && it.money()==old.money()
            }) clearChoice()
        }
        cfg=p.cfg;me=p.me;rank=p.rank;f=p.scope;menu=p.menu
        failed=false
    }
    fun submit(user:String,password:String){
        val newAccount=gate==Gate.Register
        val endpoint=if(newAccount)"/v1/register" else "/v1/login"
        work({
            val res=CloudApi.call(endpoint,obj("user" to user.trim(),"password" to password))
            res.getString("token").also{require(it.isNotBlank())}
        }){token->
            session=token
            registered=newAccount
            CloudApi.clear()
            begin()
        }
    }
    fun guest(){if(!busy){signout="";begin()}}
    private fun begin(){
        gate=Gate.App
        returning=false
        val next=pending
        if(session==null && next?.route?.locked==true){
            returning=cfg.length()>0
            pending=next
            auth()
            return
        }
        val key=session
        val want=f
        val showMenu=tab==1
        val resume=interrupted
        entering=true
        failed=true
        work({
            val identity=key?.let(::readMe)
            val same=resume?.owner!=null && resume.owner==identity?.s("uid")
            val desired=if(same)resume!!.scope else want
            loadSnapshot(key,desired,showMenu,autoPeriod && !same,identity)
        },::loadError){data->
            accept(data)
            entering=false
            interrupted=null
            if(resume!=null && resume.owner==me.s("uid")){
                if(f.day==resume.scope.day && f.period==resume.scope.period)
                    chosen=rank.rows().firstOrNull{it.id()==resume.choice?.id() && it.opt("revision")==resume.choice?.opt("revision")}
                uncertain=resume.receipt
                pending=resume.target
            }
            onboarding=registered && member && me.o("profile").s("onboardingState").isEmpty()
            registered=false
            if(!onboarding) resumeTarget()
        }
    }
    private fun resumeTarget(){
        val next=pending ?:return
        pending=null
        open(next)
    }
    fun finishProfile(patch:J){
        if(!onboarding || busy)return
        save("profile",patch,"",null)
    }
    private fun loadError(e:CloudError){
        CloudApi.clear()
        failed=true
        menu=emptyList();rank=J();comparison=J()
        error=e.messageForUi()
    }
    fun refresh(){
        if(busy)return
        if(entering){begin();return}
        val key=session
        val want=f
        val showMenu=tab==1 || route==Route.Marks || route==Route.History
        val dest=target
        work({loadSnapshot(key,want,showMenu,autoPeriod)},::loadError){p->
            // Invalidate bitmaps and replace the visible snapshot in one UI turn.
            // An earlier generation bump can refetch a just-revoked URL.
            CloudApi.clear()
            accept(p)
            if(dest.route.needsItem || dest.route==Route.Detail || dest.route==Route.Compare){
                stack=stack.take(1)
                if(dest.route!=Route.Compare)open(dest)
            }
        }
    }
    fun change(want:MealScope,trial:Boolean=false){
        val prior=if(trial)f else null
        val key=session
        val showMenu=tab==1
        val manual=want.period!=f.period && want.period.isNotEmpty()
        work({loadSnapshot(key,want,showMenu)},::loadError){p->
            if(manual)autoPeriod=false
            clearChoice()
            accept(p)
            priorTrial=prior?.takeIf{it.campus==f.campus && it.period==f.period && it.day==f.day}
            stack=stack.take(1)
        }
    }
    fun retryClock(){autoPeriod=true;refresh()}
    fun resetScope(){change(MealScope(campus=f.campus,day=f.day,period=f.period,exclude=f.exclude))}
    fun undoSkip(){
        change(f.copy(skipped=f.skipped.dropLast(1),seen=emptySet(),previous="",action="rank"))
    }
    fun fetch(path:String,body:J?=null,done:(J)->Unit){
        val key=session?:return
        work({CloudApi.call(path,body,key)},done=done)
    }
    fun choose(item:J){
        val c=cfg;val want=f;val key=session
        if(uncertain!=null){error="请先核对上次提交";return}
        work({readRank(c,want,key,item).rows().single()}){confirmed->
            if(key==null){
                chosen=confirmed
                show(Target(Route.Home))
            }else{
                val ids=rank.rows().map{it.id()}.takeIf{item.id() in it}?:listOf(item.id())
                val body=obj("day" to want.day,"period" to want.period,"ids" to ids,"chosen" to item.id(),
                    "context" to want.context(c,item))
                val payload=obj("base" to me.i("revision"),"data" to body,"requestId" to UUID.randomUUID().toString())
                write(Write("history",payload,"",Route.Home,selection=confirmed))
            }
        }
    }
    fun batch(onlyFirst:Boolean=false){
        val hide=rank.rows().let{if(onlyFirst)it.take(1) else it}
        if(hide.isNotEmpty())change(f.copy(action="batch",previous="",seen=f.seen+hide.map{it.id()}))
    }
    fun skip(item:J)=change(f.copy(action="replace",previous=item.id(),skipped=(f.skipped+item.id()).distinct()))
    fun back(){
        if(busy && gate==Gate.App)return
        if(onboarding){
            if(uncertain==null)finishProfile(obj("onboardingState" to "skipped"))
            else error="请先核对上次提交"
        }else if(gate!=Gate.App)cancel()
        else if(stack.size>1){
            positions.remove(route)
            stack=stack.dropLast(1)
            error="";message=""
        }else if(tab!=0)go(Route.Home) else logout()
    }
    fun go(r:Route,item:J?=null)=open(Target(r,item))
    private fun show(dest:Target){
        if(dest.route in tabs)stack=listOf(dest)
        else{
            positions.remove(dest.route)
            stack=stack+dest
        }
    }
    fun link(dest:Target){
        if(onboarding || entering) pending=dest
        else if(gate==Gate.App)open(dest)
        else if(gate==Gate.Welcome)pending=dest
    }
    fun open(dest:Target){
        if(busy)return
        val r=dest.route
        if(r.locked && session==null){
            pending=dest
            returning=gate==Gate.App
            auth()
            return
        }
        error="";message=""
        if(r==Route.Review && (me.s("role")!="maintainer" || f.campus !in me.strings("scopes"))){
            error="无权审核当前校区"
            return
        }
        if(r==Route.Yesterday){change(f.copy(yesterday=!f.yesterday,action="rank",previous=""));return}
        val c=cfg
        val want=f
        val key=session
        if(r==Route.Discover || r==Route.Marks || r==Route.History){
            work({readMenu(c,want)},::loadError){menu=it;show(dest)}
        }else if(r==Route.Detail || r.needsItem){
            work({
                val item=readItem(c,want,dest.id)
                if(dest.item!=null && r!=Route.Detail && listOf("revision","priceCents","status","checked","period","name","spec","place","stall").any{item.opt(it)!=dest.item.opt(it)})
                    throw CloudError(409,"changed")
                if(r==Route.Eat)readRank(c,want,key,item)
                if(r==Route.Detail)matchOffers(c,want,key,listOf(item))
                item
            },{e->
                if(e.status==404 || e.status==409){
                    stack=stack.take(1)
                    val old=dest.item
                    val fresh=menu.firstOrNull{it.id()==dest.id}
                    error="菜品已变更，"+when{
                        e.status==404->"该菜已下架"
                        fresh!=null && old!=null && fresh.money()!=old.money()->old.money()+" → "+fresh.money()+"，请重新选择"
                        else->"请刷新后重新选择"
                    }
                }else error=e.messageForUi()
            }){item->show(Target(r,item))}
        }else if(r==Route.Compare){
            val pair=rank.rows()
            if(pair.size>=2)compare(pair[0],pair[1]) else error="请选择两道菜"
        }else show(dest)
    }
    fun compare(left:J,right:J){
        val c=cfg;val scope=f;val key=session
        work({readCompare(c,scope,left.id(),right.id()).also{matchOffers(c,scope,key,it.rows())}}){
            comparison=it
            show(Target(Route.Compare))
        }
    }
    fun mark(item:J,favorite:Boolean,enable:Boolean){
        val kind=if(favorite)"favorite" else "blocked"
        val label=if(favorite)"收藏" else "避雷"
        save("marks",obj("offer" to item.id(),"kind" to kind,"enabled" to enable,"context" to f.context(cfg,item)),
            if(enable)"已"+label else "已取消"+label)
    }
    fun save(resource:String,data:J,success:String,next:Route?=null,afterMeal:MealScope?=null){
        if(uncertain!=null){error="请先核对上次提交";return}
        write(Write(resource,obj("base" to me.i("revision"),"requestId" to UUID.randomUUID().toString(),"data" to data),success,next,afterMeal))
    }
    fun undo(){if(undoId.isNotEmpty())save("undo",obj("target" to undoId),"已撤销",Route.Home)}
    fun write(task:Write){
        val key=session?:return
        val id=task.payload.s("requestId")
        val before=f
        val patch=task.payload.o("data")
        val changeCampus=task.resource=="profile" && patch.s("campus").isNotBlank() && patch.s("campus")!=before.campus
        val want=task.afterMeal?:if(changeCampus) before.enter(patch.s("campus"),before.day,before.period) else before
        val catalog=tab==1 || route==Route.Marks || route==Route.History
        val prior=me
        val verify=uncertain!=null
        work({
            fun receipt()=CloudApi.call("/v2/me/requests/"+id,null,key)
            val result=try{
                if(verify)try{receipt()}catch(e:CloudError){
                    if(e.status!=404)throw e
                    CloudApi.call("/v2/me/"+task.resource,task.payload,key)
                }else CloudApi.call("/v2/me/"+task.resource,task.payload,key)
            }catch(e:CloudError){
                if(e.status!=0)throw e
                try{receipt()}catch(v:CloudError){if(v.status==401)throw v else throw e}
            }
            require(result.s("requestId")==id && result.i("revision")>task.payload.i("base"))
            if(result.has("currentRevision") && result.i("currentRevision")!=result.i("revision"))
                throw CloudError(409,"changed")
            val p=try{loadSnapshot(key,want,catalog)}catch(e:CloudError){
                if(e.status==401)throw e else throw CloudError(0,"uncertain")
            }
            require(p.me.s("uid")==prior.s("uid") && p.me.i("revision")>=result.i("revision"))
            p
        },{e->
            if(e.status==0){
                uncertain=task
                error="未确认保存结果，请核对后再操作"
            }else{
                uncertain=null
                if(e.code=="stale_snapshot"){
                    uncertain=task
                    loadError(e)
                }else if(e.status==409){
                    work({loadSnapshot(key,before,catalog)},::loadError){p->
                        accept(p)
                        stack=stack.take(1)
                        val changed=listOf("profile" to "口味档案","favorites" to "收藏","blocked" to "避雷",
                            "meals" to "记录","history" to "历史").filter{prior.opt(it.first)?.toString()!=me.opt(it.first)?.toString()}
                        error="内容已变更，未覆盖 · "+changed.joinToString("、"){it.second}.ifEmpty{e.messageForUi()}+"，请核对"
                    }
                }else error=e.messageForUi()
            }
        }){p->
            accept(p)
            uncertain=null
            if(onboarding && task.resource=="profile"){
                onboarding=false
                if(patch.s("onboardingState")=="completed")undoId=id
                resumeTarget()
                return@work
            }
            if(task.selection!=null){
                chosen=task.selection
            }else undoId=if(task.resource=="undo")"" else id
            if(task.afterMeal!=null)clearChoice()
            if(task.next!=null){
                if(route!=task.next)show(Target(task.next))
            }else if(stack.size>1) stack=stack.dropLast(1)
            message=task.success
        }
    }
}
