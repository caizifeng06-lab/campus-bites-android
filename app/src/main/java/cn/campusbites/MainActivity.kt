package cn.campusbites

import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.view.View
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp

class MainActivity : ComponentActivity(){
    private val state by viewModels<Bites>()
    private var resume=false

    override fun onCreate(savedInstanceState: Bundle?){
        super.onCreate(null)
        enableEdgeToEdge()
        if(Build.VERSION.SDK_INT>=33) setRecentsScreenshotEnabled(false)
        window.decorView.apply {
            importantForAutofill=View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS
            if(Build.VERSION.SDK_INT>=30) importantForContentCapture=View.IMPORTANT_FOR_CONTENT_CAPTURE_NO_EXCLUDE_DESCENDANTS
            isSaveEnabled=false
        }
        var old by mutableIntStateOf(Upgrade.count(this))
        var problem by mutableStateOf("")
        if(old==0 && savedInstanceState==null) dispatch(intent)
        setContent {
            MealTheme{
                Box(Modifier.fillMaxSize().background(Color.White).systemBarsPadding().imePadding()){
                    if(old>0){
                        UpgradePage(old,problem,{finishAndRemoveTask()}){
                            if(Upgrade.clear(this@MainActivity)) old=0 else problem="清理中断，请重试"
                        }
                    }else{
                        BackHandler(state.gate!=Gate.Welcome){state.back()}
                        key(state.epoch){
                            when(state.gate){
                                Gate.Welcome->WelcomeRoute(state)
                                Gate.Login,Gate.Register->AuthPage(state.gate==Gate.Register,if(state.spokenReturn!=null)"本餐选餐" else state.pending?.route?.title.orEmpty(),
                                    state.busy,state.error,state::cancel,{state.auth(state.gate!=Gate.Register)},state::submit)
                                Gate.App->CompositionLocalProvider(LocalServerTime provides state.cfg.optLong("server_time"),
                                    LocalSnapshotStart provides state.clockStartMillis){AppRoot(state)}
                            }
                        }
                    }
                }
            }
        }
    }
    private fun dispatch(input:Intent){
        val uri=input.data?:return
        if(input.action!=Intent.ACTION_VIEW || uri.scheme!="campusbites" || uri.host!="open")return
        val parts=uri.pathSegments
        if(parts.size !in 1..2)return
        val r=routeOf(parts.first())?:return
        val raw=parts.getOrNull(1).orEmpty()
        val id=when(r){
            Route.Lists,Route.Plans -> raw.uppercase().takeIf{it.matches(Regex("[A-F0-9]{16}"))}
            Route.Room -> raw.uppercase().takeIf{it.matches(Regex("[A-HJ-NP-Z2-9]{8}"))}
            else -> raw.takeIf(::validId)
        }.orEmpty()
        if(raw.isNotEmpty() && id.isEmpty())return
        state.link(Target(r,id=id))
        setIntent(Intent(this,MainActivity::class.java))
    }
    override fun onNewIntent(intent:Intent){
        super.onNewIntent(intent)
        if(Upgrade.count(this)==0)dispatch(intent)
    }
    override fun onStart(){
        super.onStart()
        if(resume && state.gate==Gate.App && !state.busy) state.refresh()
        resume=true
    }
    override fun onSaveInstanceState(outState:Bundle){
        super.onSaveInstanceState(outState)
        outState.clear()
    }
}

@Composable
fun AppRoot(b:Bites){
    if(b.failed){
        Box(Modifier.fillMaxSize(),contentAlignment=Alignment.Center){
            Column(Modifier.padding(24.dp).verticalScroll(remember{ScrollState(0)}),verticalArrangement=Arrangement.spacedBy(12.dp)){
                if(b.busy){CircularProgressIndicator();Text("正在获取菜单…")} else{
                    Text(b.error,color=Ink)
                    Primary("重试"){b.refresh()}
                    Secondary("返回入口"){b.logout()}
                }
            }
        }
        return
    }
    if(b.onboarding){
        FirstProfile(b.cfg,b.busy,b.error,b.uncertain?.let{task->{b.write(task)}},b::finishProfile,photos=b.rank.rows())
        return
    }
    LaunchedEffect(b.cfg,b.menu){
        val snapshot=b.cfg
        val delay=refreshAfter(snapshot,b.rank.rows()+b.menu+b.me.rows("meals")+listOfNotNull(b.target.item,b.chosen))
        kotlinx.coroutines.delay(delay*1000L)
        while(b.busy)kotlinx.coroutines.delay(250)
        if(snapshot===b.cfg && b.gate==Gate.App) b.refresh()
    }
    if(b.route in setOf(Route.OfferReviews,Route.PlaceReviews,Route.WritePlace,Route.WriteOffer)){
        Column(Modifier.fillMaxSize().planBackground()){
            if(b.busy)LinearProgressIndicator(Modifier.fillMaxWidth())
            if(b.error.isNotEmpty() || b.message.isNotEmpty())
                Text(b.error.ifEmpty{b.message},Modifier.padding(16.dp).semantics{liveRegion=LiveRegionMode.Polite},
                    color=if(b.error.isEmpty())Ink else MaterialTheme.colorScheme.error)
            key(b.route,b.target.id){Content(b)}
        }
        return
    }
    Destinations(b.tab,{if(!b.busy)b.go(tabs[it])}){
        Column(Modifier.fillMaxSize()){
            if(b.busy)LinearProgressIndicator(Modifier.fillMaxWidth())
            if(b.route !in listOf(Route.Home,Route.Ai,Route.Discover,Route.Detail,Route.Mine,Route.Records))Row(Modifier.fillMaxWidth().padding(horizontal=8.dp),verticalAlignment=Alignment.CenterVertically){
                if(b.stack.size>1)IconButton(b::back,enabled=!b.busy){
                    Icon(Icons.AutoMirrored.Outlined.ArrowBack,"返回",tint=Jade)
                }else Text(if(b.member)"食间" else "游客",Modifier.padding(start=12.dp),
                    color=Jade,style=MaterialTheme.typography.titleMedium)
                Spacer(Modifier.weight(1f))
                val community=b.route in listOf(Route.Groups,Route.Changes,Route.Correction,Route.Review,Route.Photo,Route.PlaceReviews,Route.WritePlace,Route.OfferReviews,Route.WriteOffer,Route.MyReviews,Route.RatingQueue)
                if(!community && b.route!=Route.Report && b.undoId.isNotEmpty())TextButton(b::undo,enabled=!b.busy && b.uncertain==null){Text("撤销修改")}
                if(!b.member)TextButton(b::logout){Text("退出")}
                if(b.route !in listOf(Route.Groups,Route.Changes,Route.Review,Route.PlaceReviews,Route.WritePlace,Route.OfferReviews,Route.WriteOffer,Route.MyReviews,Route.RatingQueue))IconButton(b::refresh,enabled=!b.busy){Icon(Icons.Outlined.Refresh,"刷新",tint=Jade)}
            }
            if(b.error.isNotBlank() || b.message.isNotBlank() || b.uncertain!=null){
                Column(Modifier.fillMaxWidth().background(if(b.error.isBlank())Mint else MaterialTheme.colorScheme.errorContainer)
                    .padding(horizontal=18.dp,vertical=10.dp)){
                    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                        if(b.error.isNotBlank())Icon(Icons.Outlined.WarningAmber,null,tint=MaterialTheme.colorScheme.error)
                        Text(b.error.ifBlank{
                            if(b.uncertain!=null)"未确认保存结果，请核对后再操作" else b.message
                        },Modifier.semantics{liveRegion=LiveRegionMode.Polite},
                            style=MaterialTheme.typography.bodySmall)
                    }
                    if(b.message=="已收藏" && b.error.isBlank())b.savedFavorite?.let{dish->
                        TextButton({b.message="";b.savedFavorite=null;b.go(Route.Lists,dish)},enabled=!b.busy){Text("加入清单")}
                    }
                    val retry=b.uncertain
                    if(retry!=null)Secondary("核对并重试",enabled=!b.busy){b.write(retry)}
                }
            }
            key(b.route,b.target.id){Content(b)}
        }
    }
}
