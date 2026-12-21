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
            if(Build.VERSION.SDK_INT>=29) importantForContentCapture=View.IMPORTANT_FOR_CONTENT_CAPTURE_NO_EXCLUDE_DESCENDANTS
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
                                Gate.Welcome->Welcome({state.auth()},{state.auth(true)},state::guest)
                                Gate.Login,Gate.Register->AuthPage(state.gate==Gate.Register,state.pending?.route?.title.orEmpty(),
                                    state.busy,state.error,state::cancel,{state.auth(state.gate!=Gate.Register)},state::submit)
                                Gate.App->AppRoot(state)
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
        val id=parts.getOrNull(1)?.takeIf(::validId).orEmpty()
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
                if(b.busy)CircularProgressIndicator() else{
                    Text(b.error,color=Ink)
                    Primary("重试"){b.refresh()}
                    Secondary("返回入口"){b.logout()}
                }
            }
        }
        return
    }
    Destinations(b.tab,{if(!b.busy)b.go(tabs[it])}){
        Column(Modifier.fillMaxSize()){
            if(b.busy)LinearProgressIndicator(Modifier.fillMaxWidth())
            if(b.stack.size>1)TextButton(b::back,enabled=!b.busy){Text("返回")}
            if(b.error.isNotBlank() || b.message.isNotBlank()){
                Column(Modifier.fillMaxWidth().background(if(b.error.isBlank())Mint else MaterialTheme.colorScheme.errorContainer)
                    .padding(horizontal=18.dp,vertical=10.dp)){
                    Text(b.error.ifBlank{b.message},Modifier.semantics{liveRegion=LiveRegionMode.Polite})
                    val retry=b.uncertain
                    if(retry!=null)Secondary("核对并重试",enabled=!b.busy){b.write(retry)}
                }
            }
            key(b.route,b.target.id){Content(b)}
        }
    }
}
