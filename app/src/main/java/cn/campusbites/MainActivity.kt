package cn.campusbites

import android.graphics.BitmapFactory
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*

import androidx.lifecycle.viewmodel.compose.viewModel
import kotlinx.coroutines.delay
import kotlin.math.abs

val Ink=Color(0xff191E21)
val Jade=Color(0xff066553)
val Grey=Color(0xff687174)
val Tint=Color(0xffF4F5F5)
val Mint=Color(0xffE7F4EE)
val Orange=Color(0xffCD521D)
val Line=Color(0xffEBEDEC)
val White=Color.White
val R8=RoundedCornerShape(8.dp)

class MainActivity: ComponentActivity() {
    override fun onCreate(savedInstanceState:Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val state = viewModel<AppState> { AppState(this@MainActivity.application) }
            CampusApp(state)
        }
    }
}

@Composable fun Label(s:String, size:Int=13,color:Color=Ink, strong:Boolean=false, modifier:Modifier=Modifier, max:Int=Int.MAX_VALUE) {
    Text(s,modifier=modifier,color=color,fontSize=size.sp,lineHeight=(size+6).sp,
        letterSpacing=0.sp,fontWeight=if(strong) FontWeight.SemiBold else FontWeight.Normal,
        maxLines=max,overflow=TextOverflow.Ellipsis)
}
@Composable fun Space(n:Int=12)=Spacer(Modifier.size(n.dp))
@Composable fun Glyph(icon:ImageVector,desc:String,action:()->Unit) {
    Box(Modifier.size(38.dp).clip(R8).clickable(onClick=action),Alignment.Center) {
        Icon(icon,desc,Modifier.size(21.dp),tint=Ink)
    }
}
@Composable fun Section(name:String,more:String="",action:()->Unit={}) {
    Row(Modifier.fillMaxWidth().heightIn(min=39.dp),verticalAlignment=Alignment.CenterVertically) {
        Label(name,15,strong=true,modifier=Modifier.weight(1f))
        if(more!="") Label(more,12,Grey,modifier=Modifier.clip(R8).clickable(onClick=action).padding(7.dp))
    }
}
@Composable fun Action(s:String,modifier:Modifier=Modifier,primary:Boolean=true,enabled:Boolean=true,act:()->Unit) {
    val color=if(enabled)Jade else Grey
    Box(modifier.heightIn(min=39.dp).clip(R8).background(if(primary)color else White)
        .border(1.dp,color,R8).clickable(enabled=enabled,onClick=act).padding(horizontal=10.dp,vertical=7.dp),
        Alignment.Center) { Label(s,13,if(primary) White else color,true,max=1) }
}
@Composable fun Chip(s:String,modifier:Modifier=Modifier,chosen:Boolean=false,arrow:Boolean=false,act:()->Unit) {
    Row(modifier.heightIn(min=32.dp).clip(R8).background(if(chosen) Mint else Tint).clickable(onClick=act)
        .padding(horizontal=6.dp,vertical=5.dp),horizontalArrangement=Arrangement.Center,
        verticalAlignment=Alignment.CenterVertically) {
        Label(s,12,if(chosen) Jade else Ink,chosen,Modifier,max=1)
        if(arrow) Icon(Icons.Outlined.ArrowDropDown,null,Modifier.size(16.dp))
    }
}
@OptIn(ExperimentalLayoutApi::class)
@Composable fun Options(values:List<String>,selected:Set<String>,change:(String)->Unit) {
    FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp),verticalArrangement=Arrangement.spacedBy(8.dp)) {
        values.forEach { n -> Chip(n,chosen=n in selected) { change(n) } }
    }
}
@Composable fun SmallField(value:String,placeholder:String,modifier:Modifier=Modifier,update:(String)->Unit) {
    androidx.compose.foundation.text.BasicTextField(value,update,modifier.fillMaxWidth().clip(R8).background(Tint)
        .padding(horizontal=13.dp,vertical=11.dp),singleLine=true,
        textStyle=androidx.compose.ui.text.TextStyle(color=Ink,fontSize=13.sp),cursorBrush=SolidColor(Jade),
        decorationBox={inner->Box{if(value.isEmpty())Label(placeholder,13,Grey,max=1);inner()}})
}
private val photos=mutableMapOf<Int,ImageBitmap>()
private val sheets=mutableMapOf<Int,android.graphics.Bitmap>()
fun Offer.photo():Int {
    if(art>=0)return art
    val extra = listOf("炒米粉|粉丝","鸡翅|炸鸡|鸡柳|鸡米花","煎饺|锅贴","青菜|生菜|白菜|油麦|菜心|上海青|芥蓝|豆芽|炒包菜",
        "白切鸡|棒棒鸡|口水鸡|蒸鸡腿|葱鸡","咖喱|鸡扒","猪肚|肉片汤|椰子鸡|猪杂汤|煲排骨|福鼎肉片","钵钵鸡|麻辣烫|火锅|冒菜",
        "芋圆|豆花|奶冻|冰粉|糖水|奶冻|仙草|甜汤","粥","煎蛋|荷包蛋|煮鸡蛋|茶叶蛋|卤鸡蛋","水饺|抄手|红油饺",
        "肠粉|蛋肠|肉肠","煎饼|葱饼|菜饼|酱香饼|鸡蛋饼","炒饭|饭团|拌饭","烤串|串烧|腰片|烤五花")
    val more=extra.indexOfFirst{ Regex(it).containsMatchIn(name) }
    if(more>=0)return 18+more
    if(name.contains("面") && (name.contains("牛")||name.contains("肉"))) return 10
    if(name.contains("粿条")||name.contains("牛丸"))return 3
    if(name.contains("鸭") || name.contains("烧鹅"))return 9
    if(name.contains("炒河粉"))return 11
    if(name.contains("牛肉"))return 4
    if(name.contains("宫保")||name.contains("辣子"))return 2
    val keys=listOf("番茄|西红柿","鸡|香菇","宫保|辣子","汤面|米线|拉面|肠粉","牛肉饭|牛柳","鱼|虾|蟹","饺|包子|烧卖|馄饨|云吞",
        "奶茶|杨枝|甜品","蔬|沙拉|轻食","鸭|烧腊|叉烧|烧鹅","牛肉面|牛腩|牛肉粉","炒粉|炒面|河粉","汉堡|炸鸡","豆腐|麻婆",
        "蛋挞|葡挞|烘焙|面包|蛋糕","柠檬|果茶|果汁","咖啡|拿铁","排骨|烧肉|五花|猪")
    val n=keys.indexOfFirst { Regex(it).containsMatchIn(name) }
    if(n!=-1)return n
    return when(category){"饮品"->15;"轻食"->8;"面食"->3;"小吃"->6;else->listOf(1,4,9,11,17)[abs(id.hashCode()%5)]}
}
@Composable fun FoodImage(o:Offer,modifier:Modifier=Modifier,r:Int=10) {
    val res=LocalContext.current.resources
    val i=o.photo()
    val photo=remember(i) { photos.getOrPut(i) {
        val key=if(i>=18)2 else i/9
        val b=sheets.getOrPut(key) { BitmapFactory.decodeResource(res,when(key){0->R.drawable.food_sheet;1->R.drawable.food_more;else->R.drawable.food_extra}) }
        val count=if(key==2)4 else 3
        val index=i-key*9
        val w=b.width/count; val h=b.height/count
        android.graphics.Bitmap.createBitmap(b,index%count*w+3,index/count*h+3,w-6,h-6).asImageBitmap()
    } }
    Image(photo,"${o.name} · AI 示意",modifier.clip(RoundedCornerShape(r.dp)),contentScale=ContentScale.Crop)
}
@Composable fun DishRow(o:Offer,sub:String=o.location,action:()->Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick=action).padding(vertical=10.dp),
        verticalAlignment=Alignment.CenterVertically){
        FoodImage(o,Modifier.width(86.dp).height(62.dp),8)
        Space(12)
        Column(Modifier.weight(1f)) {
            Label(o.name,14,strong=true,max=1);Space(3);Label(sub,11,Grey,max=2)
        }
        Space(6);Label(money(o.price),13,Orange,true)
    }
    HorizontalDivider(color=Line)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable fun CampusApp(s:AppState) {
    MaterialTheme(colorScheme=lightColorScheme(primary=Jade,background=White,surface=White,onSurface=Ink,onBackground=Ink)) {
        LaunchedEffect(Unit) { while(true) { s.refreshDay(); delay(30000) } }
        LaunchedEffect(s.banner) { if(s.banner!="") {delay(4200);s.banner="";s.previous=null} }
        BackHandler(enabled=s.tab!=0 && s.modal.isEmpty()){s.tab=0}
        Column(Modifier.fillMaxSize().background(White).safeDrawingPadding()) {
            Box(Modifier.weight(1f).fillMaxWidth()) {
                key(s.currentUser) {
                    when(s.tab) {
                        0 -> Home(s)
                        1 -> Explore(s)
                        2 -> Journal(s)
                        else -> ProfilePage(s)
                    }
                }
                if(s.banner!="" && s.modal=="") Row(Modifier.align(Alignment.BottomCenter).padding(14.dp)
                    .fillMaxWidth().clip(R8).background(Ink).padding(start=16.dp,end=8.dp),
                    verticalAlignment=Alignment.CenterVertically) {
                    Label(s.banner,13,White,modifier=Modifier.weight(1f))
                    Label(if(s.previous!=null)"撤销" else "知道了",13,Color(0xff9AE7C6),true,
                        Modifier.clickable { if(s.previous!=null)s.undo() else s.banner="" }.padding(12.dp))
                }
            }
            HorizontalDivider(color=Line)
            Row(Modifier.fillMaxWidth()) {
                val names=listOf("选餐","发现","记录","我的")
                val icons=listOf(Icons.Outlined.RamenDining,Icons.Outlined.Explore,Icons.Outlined.CalendarToday,Icons.Outlined.PersonOutline)
                names.forEachIndexed { j,n->
                    val c=if(s.tab==j) Jade else Grey
                    Column(Modifier.weight(1f).clickable { s.tab=j }.padding(vertical=8.dp),horizontalAlignment=Alignment.CenterHorizontally) {
                        Icon(icons[j],null,Modifier.size(20.dp),tint=c);Space(3);Label(n,11,c,s.tab==j)
                    }
                }
            }
        }
        if(s.modal!="") key(s.modal) {
            val sheet=rememberModalBottomSheetState(skipPartiallyExpanded=true)
            ModalBottomSheet(onDismissRequest={s.modal=""},sheetState=sheet,containerColor=White,dragHandle=null) {
                Column(Modifier.fillMaxWidth().imePadding().verticalScroll(rememberScrollState())
                    .padding(horizontal=20.dp).padding(top=10.dp,bottom=26.dp)) {
                    Row(verticalAlignment=Alignment.CenterVertically) {
                        Label(s.modal,17,strong=true,modifier=Modifier.weight(1f));Glyph(Icons.Outlined.Close,"关闭"){s.modal=""}
                    }
                    Space(10)
                    when(s.modal) {
                        "账号与同步" -> SyncScreen(s)
                        "详情","提交纠错","维护小组","新增菜品","资料说明","菜品对比" -> DirectoryPanel(s)
                        "记一餐","口味档案","收藏与避雷","推荐历史","反馈与偏好","清除本机记录" -> PersonalPanel(s)
                        else -> FilterPanel(s)
                    }
                }
            }
        }
    }
}
