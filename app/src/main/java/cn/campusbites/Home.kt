package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.unit.dp
import kotlin.math.ceil

@Composable fun Home(s:AppState) {
    val f=s.filters
    val result=s.ranking
    val top=result.top
    val first=top.firstOrNull()
    val selected=first!=null && f.chosen.isNotEmpty() && first.item.id==f.chosen
    val scroll=rememberScrollState()
    LaunchedEffect(top.map{it.item.id},f.chosen,f.period,s.day){s.rememberHistory()}
    Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(horizontal=18.dp).padding(top=9.dp,bottom=40.dp)) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            Label("食间",17,strong=true)
            Row(Modifier.clickable{s.modal="选择校区与食堂"}.padding(10.dp),verticalAlignment=Alignment.CenterVertically) {
                Icon(Icons.Outlined.LocationOn,null,Modifier.size(15.dp),tint=Grey)
                Space(3)
                Label(if(f.place!="")f.place.take(9) else f.campus+"校区",12)
                Icon(Icons.Outlined.ArrowDropDown,null,Modifier.size(15.dp))
            }
            Spacer(Modifier.weight(1f))
            Glyph(Icons.Outlined.FavoriteBorder,"我的收藏"){s.modal="收藏与避雷"}
        }
        Space(11)
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(7.dp)) {
            Chip(f.period,arrow=true,modifier=Modifier.weight(.95f)){s.modal="餐次"}
            Chip("${f.budget}元以内",arrow=true,modifier=Modifier.weight(1.33f)){s.modal="预算"}
            Chip(if(f.light)"清淡" else "口味",Modifier.weight(.96f),f.light||f.exclude.isNotEmpty()||s.me.profile.avoids.isNotEmpty(),true){s.modal="口味"}
            Chip(if(f.yesterday)"避昨天" else "不重复",Modifier.weight(1.12f),f.yesterday,true){s.modal="不重复"}
        }
        if(f.exclude.isNotEmpty() || s.me.profile.avoids.isNotEmpty()) {
            val messages=listOfNotNull(
                s.me.profile.avoids.takeIf { it.isNotEmpty() }?.let { "长期避开"+it.joinToString("、") },
                (f.exclude-s.me.profile.avoids).takeIf { it.isNotEmpty() }?.let { "本餐避开"+it.joinToString("、") }
            )
            Row(verticalAlignment=Alignment.CenterVertically) {
                Label(messages.joinToString(" · "),11,Jade,modifier=Modifier.weight(1f))
                Label("调整",12,Grey,modifier=Modifier.clickable { s.modal="口味" }.padding(8.dp))
            }
        } else Space(10)
        Row(verticalAlignment=Alignment.CenterVertically) {
            Label(if(selected)"本餐选择" else "本餐推荐",15,strong=true)
            Space(9)
            Label(if(f.demo)"示例菜单" else "核实菜单",11,Jade,modifier=Modifier.clickable{s.modal="选择校区与食堂"}.padding(3.dp))
            Spacer(Modifier.weight(1f))
            Row(Modifier.clickable{if(f.seen.isNotEmpty()&&result.results.size<=3)s.set(f) else s.next()}.padding(vertical=11.dp),
                verticalAlignment=Alignment.CenterVertically) {
                Icon(Icons.Outlined.Refresh,null,Modifier.size(16.dp),tint=Grey); Space(4)
                Label(if(f.seen.isNotEmpty() && result.results.size<=3)"重新浏览" else "换一批",12,Grey)
            }
        }
        ServingStatus(s)
        if(f.skipped.isNotEmpty()) {
            Row(verticalAlignment=Alignment.CenterVertically) {
                Label("已跳过 "+s.menu.find{ it.id==f.skipped.last() }?.name.orEmpty(),12,Grey,modifier=Modifier.weight(1f))
                Label("撤销跳过",12,Jade,true,Modifier.clickable { s.undoSkip() }.padding(8.dp))
            }
        }
        Space(6)
        if(first!=null) {
            val o=first.item
            Box(Modifier.fillMaxWidth().clickable { s.detail(o) }) {
                FoodImage(o,Modifier.fillMaxWidth().aspectRatio(2.48f),10)
            }
            Space(9)
            Row(verticalAlignment=Alignment.CenterVertically){
                Label(o.name,16,strong=true,modifier=Modifier.weight(1f).clickable{s.detail(o)},max=2)
                Label(money(o.price),16,Orange,true)
            }
            Space(3)
            Label(o.location+"　"+first.reasons.joinToString(" · "),12,Grey,max=2)
            if(!o.demo && s.published!=null) Label("窗口核实 · "+o.verification(),11,Grey)
            Space(13)
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp)){
                Action(if(!selected)"卖完了，换一道" else "取消选择",Modifier.weight(1f),false) {
                    if(!selected)s.skip(o.id) else s.feature(o.id)
                }
                Action(if(!selected)"就吃这个" else "确认吃过",Modifier.weight(1f)) {
                    if(!selected)s.feature(o.id,true) else s.confirmMeal(o)
                }
            }
            if(selected)Label("已选定，吃完后再确认记入个人记录。",12,Grey,modifier=Modifier.padding(top=10.dp))
            Space(13)
            if(top.size>1) {
                Section("其他选择")
                top.drop(1).forEach { alt->
                    DishRow(alt.item,alt.item.location+" · "+alt.reasons.first()) { s.feature(alt.item.id) }
                }
            }
        } else {
            Column(Modifier.fillMaxWidth().padding(vertical=24.dp)){
                Label("没有符合条件的菜",16,strong=true);Space(8)
                Label(if(f.demo)"保留了你的预算和忌口，可调整本餐条件。" else "仅推荐本餐核实过的菜。历史菜单可在「发现」查看。",13,Grey)
                result.failures.forEach { (name,n)->Label("$name　$n 道",12,Grey,modifier=Modifier.padding(top=5.dp)) }
                result.nextPrice?.let {
                    val price=ceil(it).toInt()
                    Space(13);Action("预算调至 ${price} 元可选 ${result.nextName}",Modifier.fillMaxWidth()){
                        s.set(f.copy(budget=price))
                    }
                }
                Space(12);Action(if(!f.demo)"查看公开资料" else "重新选择",Modifier.fillMaxWidth(),false) {
                    if(!f.demo)s.tab=1 else s.modal="重置本餐"
                }
            }
        }
        val publicRows=remember(s.menu,f.campus) {
            val picks=listOf("咖喱鸡盖浇饭","烧鸭套餐","牛肉炒河粉","麻婆豆腐","葡挞")
            s.menu.filter { it.kind=="校内" && it.campus==f.campus && !it.stall.contains("教师") && it.price!=null }
                .sortedBy {picks.indexOf(it.name).let { n->if(n<0)99 else n }}.distinctBy{it.name}.take(3)
        }
        if(publicRows.isNotEmpty() && f.demo) {
            Space(10)
            Section("深大菜单参考","查看全部"){s.tab=1}
            Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
                publicRows.forEach { item->
                    Column(Modifier.weight(1f).clickable { s.detail(item) }) {
                        FoodImage(item,Modifier.fillMaxWidth().aspectRatio(1.68f),8)
                        Space(4);Label(item.name,12,strong=true,max=1)
                        Label(money(item.price)+" · "+item.place,11,Grey,max=1)
                    }
                }
            }
            Label("公开资料 · 非实时供应",11,Grey,modifier=Modifier.padding(top=6.dp))
        }
        val fav=s.menu.filter{it.id in s.me.favorites}
        if(fav.isNotEmpty()){
            Space(12);Section("我的收藏","全部"){s.modal="收藏与避雷"}
            fav.take(2).forEach{DishRow(it){s.detail(it)}}
        }
        Row(verticalAlignment=Alignment.CenterVertically) {
            Label(if(f.demo)"教学样例" else "本餐核实",11,Grey,modifier=Modifier.weight(1f))
            Label("深大菜单",12,Jade,true,Modifier.clickable{s.tab=1}.padding(10.dp))
            Label("重置本餐",12,Grey,modifier=Modifier.clickable{s.modal="重置本餐"}.padding(vertical=10.dp))
        }
    }
}

@Composable fun FilterPanel(s:AppState) {
    val f=s.filters
    fun apply(v:Filters){s.set(v);s.modal=""}
    when(s.modal){
        "选择校区与食堂" -> {
            var campus by remember { mutableStateOf(f.campus) }
            Options(listOf("粤海","丽湖"),setOf(campus)){campus=it}
            Space();Section("选餐范围")
            Label("公开资料只作参考。核实菜单仅列出维护组确认过的当日餐次。",12,Grey)
            Space()
            Action("使用教学样例 · 7 道菜",Modifier.fillMaxWidth(),false){apply(f.copy(campus=campus,demo=true,place="",skipped=emptyList()))}
            Space()
            Action("读取云端当餐菜单",Modifier.fillMaxWidth()){
                apply(f.copy(campus=campus,demo=false,place="",skipped=emptyList()))
                s.refreshServing()
            }
            Space()
            Action("全部核实菜单",Modifier.fillMaxWidth(),false){
                s.useLocalServing()
                apply(f.copy(campus=campus,demo=false,place="",skipped=emptyList()))
            }
            Label("按校区和餐次读取。下方可直接按食堂选择，沿用当前数据来源。",11,Grey)
            Space()
            Options(s.menu.filter{!it.demo && it.kind=="校内" && it.campus==campus}.map { it.place }.distinct(),setOf(f.place)) {
                apply(f.copy(campus=campus,place=it,demo=false,skipped=emptyList()))
            }
        }
        "餐次" -> {
            Label("切换后保留下列地点、预算和筛选，清空跳过、已选和已浏览。",12,Grey)
            Space(6)
            Label(f.description(s.me.profile),13,Jade,true)
            Space()
            Options(periods,setOf(f.period)){
                if(it==f.period) s.modal="" else apply(f.switchPeriod(it))
            }
            Space()
            Label("跨日恢复档案默认值，保留本餐忌口。",12,Grey)
            Section("重新设置","重置本餐条件"){s.modal="重置本餐"}
        }
        "重置本餐" -> {
            val defaults=s.me.profile.mealDefaults()
            Label("重置后使用",12,Grey)
            Label(defaults.description(s.me.profile),13,Jade,true)
            Space()
            Label("临时预算、清淡、排除昨天、跳过和已选将清空，长期忌口始终保留。",12,Grey)
            val temporary=f.exclude-s.me.profile.avoids
            if(temporary.isNotEmpty()) {
                Space()
                Label("是否保留本餐避开的"+temporary.joinToString("、")+"？",13,Ink,true)
                Space()
                Action("保留本餐忌口并重置",Modifier.fillMaxWidth()){apply(f.forNextDay(s.me.profile))}
                Space(8)
                Action("移除本餐忌口并重置",Modifier.fillMaxWidth(),false){apply(defaults)}
            } else {
                Space()
                Action("确认重置",Modifier.fillMaxWidth()){apply(defaults)}
            }
        }
        "预算" -> {
            var input by remember { mutableStateOf(f.budget.toString()) }
            Options(listOf(10,12,15,18,20,25,30,40).map{"${it}元"},setOf("${input}元")) {
                apply(f.copy(budget=it.dropLast(1).toInt()))
            }
            Space();SmallField(input,"1 至 500 元，整元"){input=it.filter(Char::isDigit).take(3)}
            Space();Action("使用本餐预算",Modifier.fillMaxWidth(),enabled=input.toIntOrNull() in 1..500){apply(f.copy(budget=input.toInt()))}
        }
        "口味" -> {
            var light by remember {mutableStateOf(f.light)}
            var avoid by remember {mutableStateOf(f.exclude)}
            Options(listOf("只看清淡"),if(light)setOf("只看清淡")else emptySet()){light=!light}
            Section("这顿还要避开")
            val fixed=s.me.profile.avoids
            Options(allergens,fixed+avoid){if(it !in fixed)avoid=it.toggledIn(avoid)}
            Space()
            if(fixed.isNotEmpty())Label("档案中已固定避开 "+fixed.joinToString("、")+"，可在「我的」中修改。",12,Jade)
            Label("配料不明确的菜会被排除。请向窗口核实实际原料和交叉接触情况。",12,Grey)
            Space();Action("应用本餐条件",Modifier.fillMaxWidth()){apply(f.copy(light=light,exclude=avoid))}
        }
        "不重复" -> {
            Label("只看昨天确认吃过的记录。同名、同类、同规格的菜跨窗口排除。手填只写菜名会排除全部同名菜，也可以写成「菜名（规格）」。",13,Grey)
            Space();Options(listOf("不限","排除昨天"),setOf(if(f.yesterday)"排除昨天" else "不限")) { apply(f.copy(yesterday=it=="排除昨天")) }
        }
    }
}
