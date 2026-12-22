package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*

@Composable
internal fun Modifier.planBackground():Modifier {
    val px=with(LocalDensity.current){345.dp.toPx()}
    return background(Brush.verticalGradient(listOf(Color(0xFFFFEAD0),Color(0xFFFFF5E7),Oat),endY=px))
}

@Composable
internal fun PlanCard(modifier:Modifier=Modifier,padding:Dp=14.dp,content:@Composable ColumnScope.()->Unit){
    val shape=RoundedCornerShape(20.dp)
    Column(modifier.fillMaxWidth().clip(shape).background(Color.White).padding(padding),content=content)
}

@Composable
internal fun BrandMark(size:Dp=28.dp){
    Image(painterResource(R.drawable.plan_brand),null,Modifier.size(size))
}

@Composable
internal fun DemoBadge(){
    Text("演示 · 非在售",Modifier.background(Color(0xFFFFF3DD),RoundedCornerShape(6.dp))
        .border(1.dp,Color(0xFFEAD2B2),RoundedCornerShape(6.dp)).padding(horizontal=6.dp,vertical=2.dp),
        style=MaterialTheme.typography.labelSmall,color=Color(0xFF81401E))
}

@Composable
internal fun RoundAction(icon:ImageVector,description:String,enabled:Boolean=true,onClick:()->Unit){
    IconButton(onClick,Modifier.size(48.dp),enabled=enabled){
        Box(Modifier.size(38.dp).background(Color.White,RoundedCornerShape(24.dp))
            .border(1.dp,DividerA,RoundedCornerShape(24.dp)),contentAlignment=Alignment.Center){
            Icon(icon,description,Modifier.size(20.dp),tint=if(enabled)Ink else Muted)
        }
    }
}

@Composable
internal fun PlanBar(title:String,back:()->Unit,actions:@Composable RowScope.()->Unit={}){
    Row(Modifier.fillMaxWidth().heightIn(min=56.dp),verticalAlignment=Alignment.CenterVertically,
        horizontalArrangement=Arrangement.spacedBy(6.dp)){
        RoundAction(Icons.AutoMirrored.Outlined.ArrowBack,"返回",onClick=back)
        Text(title,Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.headlineSmall)
        actions()
    }
}

@Composable
internal fun BrandBar(b:Bites,onCampus:(()->Unit)?=null){
    val demo=b.rank.rows().any{it.isDemoDish()} || b.menu.any{it.isDemoDish()}
    BrandBar(b.f.campus,b.cfg.strings("campuses"),demo,!b.busy,onCampus){site->
        b.change(b.f.enter(site,b.f.day,b.f.period).exploring(false))
    }
}

@Composable
internal fun BrandBar(campus:String,choices:List<String>,demo:Boolean,enabled:Boolean=true,
                      onCampus:(()->Unit)?=null,onChange:((String)->Unit)?=null){
    var popup by remember(campus,choices,enabled){mutableStateOf(false)}
    fun label(site:String)=site.removeSuffix("校区")+"校区"
    FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,
        verticalArrangement=Arrangement.Center){
        Row(Modifier.heightIn(min=48.dp),verticalAlignment=Alignment.CenterVertically,
            horizontalArrangement=Arrangement.spacedBy(7.dp)){
            BrandMark()
            Text("食间",Modifier.semantics{heading()},style=MaterialTheme.typography.titleMedium)
            if(demo) DemoBadge()
        }
        if(campus.isNotBlank() && (onCampus!=null || (onChange!=null && choices.isNotEmpty())))Box{
            Row(Modifier.heightIn(min=48.dp).clip(RoundedCornerShape(24.dp))
                .clickable(enabled=enabled,role=Role.Button,onClick=onCampus?:{popup=true}),
                verticalAlignment=Alignment.CenterVertically){
                Row(Modifier.background(Color.White,RoundedCornerShape(22.dp))
                    .border(1.dp,DividerA,RoundedCornerShape(22.dp)).padding(horizontal=8.dp,vertical=6.dp),
                    verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
                    Icon(Icons.Outlined.Place,null,Modifier.size(20.dp))
                    Text(label(campus),style=MaterialTheme.typography.titleSmall)
                    Icon(Icons.Outlined.ExpandMore,null,Modifier.size(16.dp))
                }
            }
            DropdownMenu(popup,{popup=false}){
                choices.forEach{c->
                    DropdownMenuItem(text={Text(label(c))},onClick={
                        popup=false
                        if(enabled && c!=campus)onChange?.invoke(c)
                    })
                }
            }
        }
    }
}

// This public snapshot is transient. It never starts a session or reuses account data.
@Composable
internal fun WelcomeRoute(b:Bites){
    var campus by remember { mutableStateOf(b.f.campus) }
    val snapshot by produceState<Snapshot?>(null,campus) {
        value=null
        try {
            value=withContext(Dispatchers.IO){loadSnapshot(null,MealScope(campus=campus),false)}
        }catch(e:CancellationException){throw e}
        catch(_:Exception){value=null}
    }
    val preview=snapshot?.takeIf{campus.isEmpty() || campus==it.scope.campus}
    CompositionLocalProvider(LocalServerTime provides (preview?.cfg?.optLong("server_time")?:0L),
        LocalSnapshotStart provides (preview?.clockStartMillis?:-1L)){
        Welcome({b.auth()},{b.auth(true)},b::guest,b.signout,preview=preview,onCampus={
            campus=it
            b.f=MealScope(campus=it)
        })
    }
}
