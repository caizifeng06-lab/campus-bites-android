package cn.campusbites

import androidx.compose.foundation.ScrollState
import androidx.compose.runtime.*
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import java.util.UUID
import kotlinx.coroutines.*

val tabs=listOf(Route.Home,Route.Discover,Route.Ai,Route.Records,Route.Mine)
private fun CloudError.messageForUi()=when(code){
    "locked_meal"->"该餐已锁定，请先解锁再修改"
    "share_expired"->"分享已过期或撤回"
    "collection_changed"->"内容已更新，请重新读取"
    "invalid_collection"->"请检查名称、日期和预算"
    "collection_not_found"->"内容不存在或已删除"
    "bad_tags"->"请重新选择评价标签"
    "bad_comment"->"请检查短评长度和内容"
    "already_reported"->"这条评价已举报，请勿重复提交"
    "stale_cursor"->"评价有更新，请刷新后再看"
    "unknown_target"->"评价对象暂不可用"
    "unknown_meal"->"原餐已变化，请取消关联后重试"
    "group_exists"->"本校区已有同名小组，可以直接加入"
    "bad_group"->"名称请用 2–12 个汉字，不含联系方式"
    "group_forbidden"->"请先核对校区和小组成员身份"
    "duplicate_change"->"有相同申请待审核，请先查看纠错进度"
    "already_reviewed"->"审核状态已变化，请重查进度"
    "change_unconfirmed"->"申请结果未确认，请重试"
    "anonymous"->"公开服务异常，请稍后重试"
    "upgrade"->"需要更新应用才能继续"
    "stale_snapshot"->"内容已变化，请刷新"
    "bad_username"->"账号请使用 3–24 位小写字母、数字或下划线"
    "bad_password"->"请输入 8–128 位有效密码"
    "username_taken"->"账号已被使用"
    "duplicate_order"->"这笔已导入，请在报表查看"
    "similar_order"->"有同店同金额订单，请重新识别并核对"
    "login_failed"->"账号或密码错误"
    "invalid_response"->"加载失败，请重试"
    "ledger_inconsistent"->"记录暂时无法核对，请稍后重试"
    "suggestion_changed"->"反馈建议有变化，请重新查看"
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
    private var reviewVersion=0L
    private fun observeRatings(data:J,required:Boolean=false){
        reviewVersion=ratingFloor(data,maxOf(reviewVersion,if(required)1L else 0L))
    }
    private var sequence=0
    var epoch by mutableIntStateOf(0)
    var error by mutableStateOf("")
    var message by mutableStateOf("")
    var signout by mutableStateOf("")
    var failed by mutableStateOf(false)
    internal var clockStartMillis by mutableLongStateOf(-1L)
        private set
    var cfg by mutableStateOf(J())
    var me by mutableStateOf(J())
    var f by mutableStateOf(MealScope())
    var rank by mutableStateOf(J())
    // Two empty menu results can still identify different snapshots.
    var menu by mutableStateOf(emptyList<J>(),referentialEqualityPolicy())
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
    internal var completed by mutableStateOf<MealCompletion?>(null)
        private set
    var chosen by mutableStateOf<J?>(null)
    var priorTrial by mutableStateOf<MealScope?>(null)
        private set
    val places get()=cfg.strings("places")
    fun placesFor(campus:String)=cfg.o("placesByCampus").strings(campus)
    var editingFilters by mutableStateOf(false)
    fun editMealFilters(){
        if(!busy){go(Route.Home);editingFilters=true}
    }
    fun clearChoice(){chosen=null}
    private var returning=false
    private var entering=false
    private var registered=false
    var onboarding by mutableStateOf(false)
        private set
    // Never use a suspended scope until the service has identified the same account.
    private var draft:MealDraft?=null
    internal fun discardDraft(){draft=null}
    internal fun editor(item:J?,row:J?):MealDraft{
        val saved=draft
        if(saved!=null && saved.belongs(me,f,item,row))return saved
        return MealDraft(me.s("uid"),me.i("revision"),f,item,row).also{if(member)draft=it}
    }
    private data class Resume(val owner:String,val scope:MealScope,val target:Target,val choice:J?,
        val receipt:Write?,val draft:MealDraft?)
    private var interrupted:Resume?=null
    // Only the guest's explicit, reviewed meal survives the sign-in screen. Never persisted.
    internal var spokenReturn by mutableStateOf<SpokenReturn?>(null)
    internal var aiPreview:AiPreview?=null
    internal var savedFavorite by mutableStateOf<J?>(null)
    internal fun signInForMeal(resume:SpokenReturn){
        if(busy || member || gate!=Gate.App)return
        returning=true
        spokenReturn=resume
        auth()
    }
    private var autoPeriod=true

    private fun <T> work(run:()->T,fail:(CloudError)->Unit={error=it.messageForUi()},submitted:Write?=null,done:(T)->Unit){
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
                if(e.status==401 && session!=null){
                    if(e.code=="verify_after_login")uncertain=submitted
                    expireSession()
                }else fail(e)
            }
        }
    }

    private fun expireSession(){
        val resume=if(member) Resume(me.s("uid"),f,target,chosen,uncertain,draft) else null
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
            acceptDirectory(body,reply)
        }catch(e:CloudError){
            if(e.status==401 && key!=null && current==epoch && key==session)expireSession()
            throw e
        }
    }

    internal fun acceptDirectory(body:J,reply:J):J{
        (menu as? DirectorySnapshot ?: DirectorySnapshot(menu)).check(cfg,f,body,reply)
        observeRatings(reply)
        return reply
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
        editingFilters=false
        aiPreview=null
        spokenReturn=null
        savedFavorite=null
        sequence++
        priorTrial=null
        completed=null
        busy=false
        session=null
        discardDraft()
        configRevisions.clear()
        reviewVersion=0L
        reviewNeedsRefresh=false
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
            signout="正在退出账号"
            val ticket=epoch
            viewModelScope.launch {
                val sent=withContext(Dispatchers.IO){runCatching{CloudApi.call("/v1/logout",J(),key)}.isSuccess}
                if(ticket==epoch && gate==Gate.Welcome)
                    signout=if(sent)"已安全退出" else "本机已退出，联网后请检查账号状态"
            }
        }
    }
    private fun changedOffer(old:J, fresh:J?):String{
        val why=when {
            fresh==null -> "该菜已不在本餐菜单"
            fresh.s("status")!="供应" -> fresh.s("status").ifBlank{"暂不可选"}
            old.money()!=fresh.money() -> old.money()+" → "+fresh.money()
            else -> "供应或选择条件有更新"
        }
        return "菜品已变更，$why，请重新选择"
    }
    private fun recoverOffer(e:CloudError,old:J?){
        if(e.status!=404 && e.status!=409){error=e.messageForUi();return}
        val key=session
        val want=f
        stack=stack.take(1)
        discardDraft()
        if(old?.id()==chosen?.id())clearChoice()
        work({loadSnapshot(key,want,true)},::loadError){p->
            accept(p)
            error=if(old==null)"菜品已变更，请重新选择"
                else changedOffer(old,p.menu.firstOrNull{it.id()==old.id()})
        }
    }
    internal fun accept(p:Snapshot,confirmation:J?=null){
        checkPins(p.cfg,p.cfg)
        checkReceiptMedia(p.cfg,p.me)
        val campus=p.scope.campus
        val next=p.cfg.optLong("config_version")
        if(next < (configRevisions[campus] ?: 0L) ||
            p.cfg.optLong("catalog_version") < cfg.optLong("catalog_version") ||
            p.cfg.optLong("media_version") < cfg.optLong("media_version") ||
            (member && (p.me.s("uid") != me.s("uid") || p.me.i("revision") < me.i("revision"))))
            throw CloudError(409,"stale_snapshot")
        val floor=ratingFloor(p.cfg,reviewVersion)
        reviewVersion=if(p.rank.length()==0)floor else ratingFloor(p.rank,floor)
        configRevisions[campus]=next
        if (cfg.optLong("media_version") != p.cfg.optLong("media_version")) CloudApi.clear()
        if(p.scope.campus!=f.campus || p.scope.day!=f.day || p.scope.period!=f.period){
            positions.clear()
            priorTrial=null
            completed=null
            clearChoice()
            discovery=DiscoveryState()
            comparison=J()
        }
        // A history acknowledgement confirms the write, not continued availability.
        // Compare the original selection, but only expose rows from this snapshot.
        (confirmation ?: chosen)?.let{old->
            val ranked=p.rank.rows().firstOrNull{it.id()==old.id()}
            val fresh=ranked ?: p.checkedChoice ?: p.menu.firstOrNull{it.id()==old.id()}
            if(fresh==null || fresh.id()!=old.id() || fresh.opt("revision")!=old.opt("revision") ||
                fresh.money()!=old.money() || fresh.s("status")!="供应" ||
                (fresh.has("expiresAt") && fresh.optLong("expiresAt")<=p.cfg.optLong("server_time")) ||
                old.id() in p.me.strings("blocked") || (ranked==null && p.checkedChoice==null)){
                clearChoice()
                // An intentional personal block is not a public menu conflict.
                if(old.id() !in p.me.strings("blocked")) error=changedOffer(old,fresh)
            }else chosen=fresh
        }
        if(completed?.lookup(p.me)==null)completed=null
        // A saved profile can reorder the first recommendation while Home is off screen.
        // Cancelling the editor or refreshing unchanged preferences keeps the reader's position.
        if(failed || (route==Route.Profile && me.o("profile").toString()!=p.me.o("profile").toString())){
            positions.remove(Route.Home)
        }
        clockStartMillis=p.clockStartMillis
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
            val verify=if(same)resume!!.target.item?.takeIf{resume.target.route==Route.Eat} ?: resume.choice else null
            loadSnapshot(key,desired,showMenu,autoPeriod && !same,identity,selected=verify)
        },::loadError){data->
            accept(data)
            entering=false
            interrupted=null
            if(resume!=null && resume.owner==me.s("uid")){
                if(f==resume.scope && resume.choice!=null)
                    chosen=(rank.rows()+listOfNotNull(data.checkedChoice)).firstOrNull{
                        it.id()==resume.choice.id() && it.opt("revision")==resume.choice.opt("revision") &&
                            it.money()==resume.choice.money()
                    }
                uncertain=resume.receipt
                when{
                    uncertain!=null -> error="未确认保存结果，请核对后再操作"
                    resume.draft!=null -> {
                        val destination=resume.draft.restore(data)
                        pending=null
                        if(destination==null){
                            clearChoice()
                            error="原草稿已失效，请重新核对"
                        }else{
                            show(destination)
                            draft=resume.draft
                            message="已恢复未保存的草稿，请核对后再提交"
                        }
                    }
                    else->pending=resume.target
                }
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
        val selected=if(dest.route==Route.Eat)dest.item else chosen
        work({loadSnapshot(key,want,showMenu,autoPeriod,selected=selected)},::loadError){p->
            // Invalidate bitmaps and replace the visible snapshot in one UI turn.
            // An earlier generation bump can refetch a just-revoked URL.
            CloudApi.clear()
            accept(p)
            val active=draft
            if(active!=null){
                val restored=active.restore(p)
                if(restored==null){
                    discardDraft()
                    stack=stack.take(1)
                    if(error.isBlank())error="原草稿已失效，请重新核对"
                }else if(dest.route==Route.Eat)stack=stack.dropLast(1)+restored
            }else if(dest.route.needsItem || dest.route==Route.Detail || dest.route==Route.Compare){
                stack=stack.take(1)
                if(dest.route!=Route.Compare && error.isBlank())open(dest)
            }
        }
    }
    fun change(want:MealScope,trial:Boolean=false,keepDraft:Boolean=false,afterChange:(()->Unit)?=null){
        val prior=if(trial)f else null
        val key=session
        val showMenu=tab==1
        val manual=want.period!=f.period && want.period.isNotEmpty()
        work({loadSnapshot(key,want,showMenu)},{e->if(keepDraft)error=e.messageForUi() else loadError(e)}){p->
            if(manual)autoPeriod=false
            completed=null
            clearChoice()
            accept(p)
            priorTrial=prior?.takeIf{it.campus==f.campus && it.period==f.period && it.day==f.day}
            stack=stack.take(1)
            afterChange?.invoke()
        }
    }
    fun retryClock(){autoPeriod=true;refresh()}
    fun resetScope(){change(MealScope(campus=f.campus,day=f.day,period=f.period,exclude=f.exclude))}
    fun undoSkip(){
        change(f.copy(skipped=f.skipped.dropLast(1),seen=emptySet(),previous="",action="rank"))
    }
    internal suspend fun background(path:String,body:J):J? {
        val key=session?:return null
        val data=try{withContext(Dispatchers.IO){CloudApi.call(path,body,key)}}
        catch(ex:CloudError){
            if(session!=key)return null
            if(ex.status!=401)throw ex
            expireSession()
            return null
        }
        return data.takeIf{session==key}
    }
    fun fetch(path:String,body:J?=null,done:(J)->Unit){
        val key=session?:return
        work({CloudApi.call(path,body,key)},done=done)
    }
    // A snippet belongs to one detail view. Loading it must not lock unrelated
    // actions, clear a stale editor, or fall back to anonymous data on logout.
    internal suspend fun reviewPreview(kind:String,id:String):J{
        val token=session
        val owner=me
        val stamp=epoch
        val screen=target
        val config=cfg
        fun current()=stamp==epoch && token==session && owner===me && config===cfg &&
            screen===target && gate==Gate.App
        if(!current())throw CloudError(0,"superseded")
        val path=reviewPreviewPath(kind,id)
        return try{
            val reply=withContext(Dispatchers.IO){CloudApi.call(path,token=token)}
            if(!current())throw CloudError(0,"superseded")
            val page=checkedReviewPreview(reply,kind,id)
            if(token==null && page.optBoolean("mineVisible"))throw CloudError(0,"invalid_response")
            observeRatings(page,required=true)
            page
        }catch(e:CloudError){
            if(e.status==401 && token!=null && current())expireSession()
            throw e
        }
    }

    internal var reviewNeedsRefresh by mutableStateOf(false)
        private set
    internal fun reviewFailure(failure:CloudError,method:String){
        error=when{
            failure.status==409 && failure.code=="changed"->{
                if(method=="PUT" || method=="DELETE")reviewNeedsRefresh=true
                "评价已变化，请刷新评价并核对后再提交"
            }
            method!="GET" && (failure.status==0 || failure.status>=500)->"提交结果待核对，请刷新评价或按原请求重试"
            else->failure.messageForUi()
        }
    }
    internal fun reviewReadBack(response:J,id:String,kind:String,old:J?):J{
        val page=reviewPage(response,id,kind,old)
        // A failed read or a later page cannot unlock the stale draft.
        if(old==null)reviewNeedsRefresh=false
        return page
    }
    fun reviews(path:String,body:J?=null,method:String="POST",done:(J)->Unit){
        val token=session
        if(body!=null && token==null){error="请先登录";return}
        if(body!=null && reviewNeedsRefresh && (method=="PUT" || method=="DELETE")){
            error="请先刷新评价";return
        }
        work({CloudApi.call(path,body,token,method)},{failure->
            reviewFailure(failure,if(body==null)"GET" else method)
        }){response->
            observeRatings(response,required=true)
            done(response)
        }
    }
    fun submitChange(entry:J,decision:J?=null,done:(J)->Unit){
        val key=session?:return
        work({resolveChange(entry,decision){path,body->CloudApi.call(path,body,key)}},{failure->
            val summary=failure.detail.put("item",entry.o("item")).conflictSummary()
            error=if(failure.status==409 && summary.isNotBlank())"请刷新核对 · $summary" else failure.messageForUi()
        },done=done)
    }
    fun recordNow(item:J){
        if(busy || completed!=null || chosen?.id()!=item.id())return
        if(!member){go(Route.Eat,item);return}
        val data=obj("offer" to item.id(),"context" to f.context(cfg,item))
        val after=MealScope(campus=f.campus,period=f.period,day=f.day,exclude=f.exclude)
        save("meals",data,"已记入就餐记录",Route.Home,after)
    }
    internal fun undoMeal(receipt:MealCompletion){
        if(receipt==completed && receipt.canUndo(me))
            save("undo",obj("target" to receipt.request),"已撤销记餐",Route.Home)
    }
    fun continueChoosing(){
        if(completed!=null)change(f)
    }
    fun choose(item:J){
        val c=cfg;val want=f;val key=session
        if(uncertain!=null){error="请先核对上次提交";return}
        work({readRank(c,want,key,item).rows().single()},{recoverOffer(it,item)}){confirmed->
            if(key==null){
                completed=null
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
        else if(route==Route.Home && chosen!=null)clearChoice()
        else if(stack.size>1){
            discardDraft()
            val fromReviews=route in listOf(Route.OfferReviews,Route.PlaceReviews,Route.WritePlace,Route.WriteOffer,Route.RatingQueue)
            positions.remove(route)
            stack=stack.dropLast(1)
            error="";message=""
            if(fromReviews && route==Route.Detail && reviewVersion>cfg.optLong("rating_version")){
                val dest=target
                val key=session
                val scope=f
                val current=J(cfg.toString()).put("rating_version",reviewVersion)
                // Remove old numbers while the detail is being refreshed, including on network failure.
                val bare=J(dest.item.toString()).apply{remove("ratingSummary");remove("placeRatingSummary")}
                stack=stack.dropLast(1)+Target(Route.Detail,bare)
                work({readItem(current,scope,dest.id).also{matchOffers(current,scope,key,listOf(it))}},
                    {recoverOffer(it,dest.item)}){stack=stack.dropLast(1)+Target(Route.Detail,it)}
            }else if(route==Route.Home)refreshOldRank()
        }else if(tab!=0)go(Route.Home) else logout()
    }
    private fun refreshOldRank(){
        if(reviewVersion>rank.optLong("rating_version") && cfg.has("rating_version")){
            rank=J()
            refresh()
        }
    }
    fun go(r:Route,item:J?=null)=open(Target(r,item))
    private fun show(dest:Target){
        if(dest!=target)discardDraft()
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
        if(r in listOf(Route.Review,Route.RatingQueue) && (me.s("role")!="maintainer" || f.campus !in me.strings("scopes"))){
            error="无权审核当前校区"
            return
        }
        if(r in listOf(Route.WritePlace,Route.PlaceReviews,Route.WriteOffer,Route.OfferReviews)){
            if(!validId(dest.id)){error="请从门店进入评价";return}
            if(target!=dest)show(dest)
            return
        }
        if(r==Route.Home){show(dest);refreshOldRank();return}
        if(r==Route.Yesterday){change(f.copy(yesterday=!f.yesterday,action="rank",previous=""));return}
        val c=cfg
        val want=f
        val key=session
        // Saving a meal deliberately skips ranking. Keep account controls accessible
        // if the independent refresh fails, but never infer active preferences locally.
        if(needsFeedbackSnapshot(r)){
            show(dest)
            refresh()
            return
        }
        if(r==Route.Feedback){
            val selected=chosen
            work({loadSnapshot(key,want,false,selected=selected)}){p->
                accept(p)
                show(dest)
            }
        }else if(r==Route.Discover || r==Route.Marks || r==Route.History){
            work({readMenu(c,want)},::loadError){menu=it;show(dest)}
        }else if(r==Route.Detail || r.needsItem){
            work({
                val item=readItem(c,want,dest.id)
                if(dest.item!=null && r!=Route.Detail && listOf("revision","priceCents","status","checked","period","name","spec","place","stall").any{item.opt(it)!=dest.item.opt(it)})
                    throw CloudError(409,"changed")
                if(r==Route.Eat)readRank(c,want,key,item)
                if(r==Route.Detail)matchOffers(c,want,key,listOf(item))
                item
            },{recoverOffer(it,dest.item)}){item->show(Target(r,item))}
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
        val priorItem=target.item ?: stack.dropLast(1).lastOrNull()?.item
        val key=session?:return
        val id=task.payload.s("requestId")
        val before=f
        val patch=task.payload.o("data")
        val changeCampus=task.resource=="profile" && patch.s("campus").isNotBlank() && patch.s("campus")!=before.campus
        val want=task.afterMeal?:if(changeCampus) before.enter(patch.s("campus"),before.day,before.period) else before
        val catalog=tab==1 || route==Route.Marks || route==Route.History
        val prior=me
        val verify=uncertain!=null
        val finishing=task.resource=="meals" && task.afterMeal!=null
        val selected=chosen
        work({
            fun receipt()=CloudApi.call("/v2/me/requests/"+id,null,key)
            val result=try{
                if(verify)try{receipt()}catch(e:CloudError){
                    if(e.status!=404)throw e
                    CloudApi.call("/v2/me/"+task.resource,task.payload,key)
                }else CloudApi.call("/v2/me/"+task.resource,task.payload,key)
            }catch(e:CloudError){
                if(e.status!=0)throw e
                try{receipt()}catch(v:CloudError){
                    if(v.status==401)throw CloudError(401,"verify_after_login") else throw e
                }
            }
            require(result.s("requestId")==id && result.s("resource")==task.resource &&
                result.opt("revision") is Int && result.i("revision")>task.payload.i("base"))
            if(!finishing && result.has("currentRevision") && result.i("currentRevision")!=result.i("revision"))
                throw CloudError(409,"changed")
            val p=try{loadSnapshot(key,want,catalog,deferRank=finishing,selected=task.selection ?: selected)}catch(e:CloudError){
                if(e.status==401)throw CloudError(401,"verify_after_login") else throw CloudError(0,"uncertain")
            }
            require(p.me.s("uid")==prior.s("uid") && receiptIsCurrent(result,p.me))
            if(task.selection!=null){
                val original=patch.o("context")
                if(p.me.i("revision")!=result.i("revision") || original.s("campus")!=p.scope.campus ||
                    original.s("day")!=p.scope.day || original.s("period")!=p.scope.period)
                    throw CloudError(409,"changed")
            }
            p to result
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
                    val old=task.selection ?: selected?.takeIf{finishing}
                    if(old!=null && e.code in setOf("changed","no_longer_eligible","offer_gone","stale_context","catalog_changed")){
                        recoverOffer(e,old)
                        return@work
                    }
                    work({loadSnapshot(key,before,catalog || old!=null,selected=selected)},::loadError){p->
                        accept(p)
                        stack=stack.take(1)
                        discardDraft()
                        if(error.isNotBlank())return@work
                        val changed=listOf("profile" to "口味档案","favorites" to "收藏","blocked" to "避雷",
                            "meals" to "记录","history" to "历史").filter{prior.opt(it.first)?.toString()!=me.opt(it.first)?.toString()}
                        error="内容已变更，未覆盖 · "+changed.joinToString("、"){it.second}.ifEmpty{e.messageForUi()}+"，请核对"
                    }
                }else error=e.messageForUi()
            }
        },submitted=task){(p,result)->
            if(finishing)clearChoice()
            discardDraft()
            accept(p,task.selection)
            uncertain=null
            if(onboarding && task.resource=="profile"){
                onboarding=false
                if(patch.s("onboardingState")=="completed")undoId=id
                resumeTarget()
                return@work
            }
            if(task.selection!=null)completed=null
            else undoId=if(task.resource=="undo")"" else id
            if(finishing){
                clearChoice()
                priorTrial=null
                completed=MealCompletion.resolve(id,result,p.me)
                if(completed==null){
                    undoId=""
                    show(Target(Route.Records))
                    message="申请已处理，当前记录已变化，请核对记录。"
                    return@work
                }
                if(completed?.canUndo(p.me)!=true)undoId=""
            }
            if(task.next!=null){
                if(route!=task.next)show(Target(task.next))
            }else if(stack.size>1) stack=stack.dropLast(1)
            if(task.resource=="marks" && patch.s("kind")=="favorite"){
                val key=patch.s("offer")
                savedFavorite=if(patch.optBoolean("enabled") && key in me.strings("favorites"))
                    (rank.rows()+menu+listOfNotNull(priorItem)).firstOrNull{it.id()==key}
                else null
            }
            message=task.success
        }
    }
}
