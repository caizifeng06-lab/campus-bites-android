package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import java.time.*
import java.time.format.DateTimeFormatter

private val shortDay=DateTimeFormatter.ofPattern("M月d日")

@Composable fun Journal(s:AppState) {
    var start by remember(s.day) {mutableStateOf(s.day.with(DayOfWeek.MONDAY))}
    var selected by remember(s.day){ mutableStateOf<LocalDate?>(null) }
    var report by remember { mutableStateOf(false) }
    if(report) {
        MealReportPage(s, selected) { report=false }
        return
    }
    val week=s.me.meals.filter { it.day in start.toString()..start.plusDays(6).toString() }
    val visible=week.filter { selected==null || it.day==selected.toString() }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal=18.dp).padding(top=9.dp,bottom=70.dp)) {
        Row(verticalAlignment=Alignment.CenterVertically){
            Label("记录",18,strong=true,modifier=Modifier.weight(1f))
            Label("口味报表",12,Jade,true,Modifier.clickable { report=true }.padding(8.dp))
            Glyph(Icons.Outlined.History,"推荐历史"){s.modal="推荐历史"}
            Glyph(Icons.Outlined.Add,"新建记录"){s.record(null)}
        }
        Space()
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
            Glyph(Icons.Outlined.ChevronLeft,"上周"){start=start.minusWeeks(1);selected=null}
            Label(start.format(shortDay)+" — "+start.plusDays(6).format(shortDay),14,strong=true,
                modifier=Modifier.clickable { start=s.day.with(DayOfWeek.MONDAY);selected=null })
            Glyph(Icons.Outlined.ChevronRight,"下周"){if(start.plusWeeks(1)<=s.day){ start=start.plusWeeks(1);selected=null }}
        }
        Space()
        Row {
            repeat(7){i->
                val day=start.plusDays(i.toLong());val on=day==selected
                Column(Modifier.weight(1f).clip(R8).background(if(on) Mint else White)
                    .clickable {selected=if(on)null else day}.padding(vertical=6.dp),horizontalAlignment=Alignment.CenterHorizontally) {
                    Label("一二三四五六日"[i].toString(),11,Grey);Space(4)
                    Label(day.dayOfMonth.toString(),13,if(day==s.day)Jade else Ink,true)
                    Space(4);Box(Modifier.size(5.dp).background(if(week.any{it.day==day.toString()}) Jade else White,CircleShape))
                }
            }
        }
        Space();HorizontalDivider(color=Line)
        Row(Modifier.fillMaxWidth().padding(vertical=16.dp),horizontalArrangement=Arrangement.SpaceEvenly){
            Label("本周 ${week.size} 餐",12)
            Label("·",12,Grey)
            Label("${week.map{it.location}.filter{it.isNotEmpty()}.distinct().size} 个地点",12)
            Label("·",12,Grey)
            Label("${week.distinctBy{it.name}.size} 道菜",12)
        }
        if(visible.isEmpty()){
            Space(16);Label("这段时间还没有记录",15,strong=true)
            Space(5);Label("只有你确认吃过的菜才会出现在这里。",12,Grey)
            Space(15);Action("补记一餐",primary=false){s.record(null)}
        }
        for((date,list) in visible.groupBy{it.day}.toSortedMap(reverseOrder())){
            Label(LocalDate.parse(date).format(shortDay)+"　·　${list.size} 餐",12,Grey,
                modifier=Modifier.fillMaxWidth().clip(R8).background(Tint).padding(horizontal=10.dp,vertical=5.dp))
            for(m in list){
                val o=s.menu.find{it.id==m.offer && it.name==m.name}
                Row(Modifier.fillMaxWidth().clickable {s.record(o,m)}.padding(vertical=12.dp),verticalAlignment=Alignment.CenterVertically) {
                    if(o!=null)FoodImage(o,Modifier.size(68.dp,62.dp),8)
                    else Box(Modifier.size(68.dp,62.dp).background(Mint,R8),Alignment.Center){Icon(Icons.Outlined.Restaurant,null,tint=Jade)}
                    Space(12)
                    Column(Modifier.weight(1f)){
                        Label(m.name,14,strong=true,max=1)
                        Label(listOfNotNull(m.period,m.location.ifBlank{m.source},m.price?.let{money(it)}).joinToString(" · "),11,Grey,max=1)
                        val tags=listOf(m.rating,m.note,m.action).filter{it!=""}
                        if(tags.isNotEmpty())Label(tags.joinToString("  "),11,Jade,max=2)
                        if(m.comment.isNotBlank())Label(m.comment,12,Grey,max=2)
                    }
                    if(o!=null)Glyph(if(o.id in s.me.favorites)Icons.Outlined.Favorite else Icons.Outlined.FavoriteBorder,"收藏记录"){s.star(o)}
                }
                HorizontalDivider(color=Line)
            }
            Space(10)
        }
        Space();Section("最近记录","全部反馈"){s.modal="反馈与偏好"}
        s.me.meals.take(6).forEach{m->
            Label(m.day+"　"+m.name,12,Grey,modifier=Modifier.fillMaxWidth().clickable{s.record(s.menu.find{it.id==m.offer},m)}.padding(vertical=9.dp))
        }
    }
}

@Composable private fun Setting(text:String,value:String,click:()->Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick=click).padding(vertical=14.dp),verticalAlignment=Alignment.CenterVertically) {
        Label(text,14,strong=true);Space(15)
        Spacer(Modifier.weight(1f))
        Label(value,12,Grey,modifier=Modifier.widthIn(max=184.dp),max=2)
        Space(4);Icon(Icons.Outlined.ChevronRight,null,Modifier.size(16.dp),tint=Grey)
    }
    HorizontalDivider(color=Line)
}
@Composable fun ProfilePage(s:AppState) {
    val p=s.me.profile
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal=18.dp).padding(top=16.dp,bottom=55.dp)){
        Label("我的",18,strong=true);Space(20)
        Row(verticalAlignment=Alignment.CenterVertically,modifier=Modifier.clickable{s.modal="账号与同步"}) {
            Box(Modifier.size(48.dp).background(Mint,CircleShape),Alignment.Center){Icon(Icons.Outlined.PersonOutline,null,tint=Jade)}
            Space()
            Column(Modifier.weight(1f)) {
                Label(s.currentUser?:"本机访客",15,strong=true)
                Label(if(s.currentUser==null)"可直接选餐，记录仅保存在本机" else "已登录 · 手动备份与恢复",12,Grey)
            }
            Icon(Icons.Outlined.ChevronRight,"账号与同步",tint=Grey)
        }
        AccountSummary(s)
        Space(14)
        Section("口味档案","编辑"){s.modal="口味档案"}
        Setting("常用食堂",p.place.ifEmpty{"未设置"}){s.modal="口味档案"}
        Setting("常用预算",p.budget?.let{"$it 元"}?:"未设置"){s.modal="口味档案"}
        Setting("喜欢的口味",(p.likes+listOfNotNull(p.spice.takeIf{it!=""})).joinToString(" · ").ifBlank{"未知"}){s.modal="口味档案"}
        Setting("明确不吃",p.avoids.joinToString(" · ").ifBlank{"未设置"}){s.modal="口味档案"}
        Space(14)
        Setting("反馈与偏好","已确认 ${s.me.meals.count{it.action!=""}} 项"){s.modal="反馈与偏好"}
        Setting("收藏与避雷","${s.me.favorites.size} 个收藏"){s.modal="收藏与避雷"}
        Setting("推荐历史","${s.me.history.size} 次"){s.modal="推荐历史"}
        Space(14)
        Setting("维护小组","目录纠错 · 审核"){s.modal="维护小组"}
        Setting("账号与同步","隐私与备份"){s.modal="账号与同步"}
        Setting("资料说明","来源与许可"){s.modal="资料说明"}
        Setting("清除本机记录",""){s.modal="清除本机记录"}
    }
}
@Composable fun PersonalPanel(s:AppState) {
    when(s.modal) {
        "口味档案"->ProfileForm(s)
        "记一餐"->MealForm(s)
        "清除本机记录"->{
            Label("将清空当前身份在此设备上的口味、就餐、收藏和推荐历史。不会删除服务端备份，此操作无法撤销。")
            Space();Action("确认清除本机数据"){s.clearPrivate();s.modal=""}
        }
        "收藏与避雷"->{
            val a=s.me
            if(a.favorites.isEmpty() && a.hidden.isEmpty())Label("暂无内容。在详情页可收藏或避雷。",13,Grey)
            listOf("收藏" to a.favorites,"避雷" to a.hidden).forEach { (name,set)->
                if(set.isNotEmpty())Section(name)
                s.menu.filter { it.id in set }.forEach {o->
                    DishRow(o,if(o.id in a.hidden && o.id !in a.blocked)"来自吃后反馈，可在反馈与偏好撤回" else o.location){s.detail(o)}
                }
            }
        }
        "推荐历史"->{
            Label("仅保留最近 60 次推荐。选择不等于吃过。",12,Grey)
            Space();Action("清空推荐历史",primary=false) {s.update(s.me.copy(history=emptyList()),"已清空历史");s.modal=""}
            s.me.history.forEach { h->
                Space();Label(h.day+"　"+h.period,12,Grey)
                Label(h.ids.mapNotNull { id->s.menu.find { it.id==id }?.name?.plus(if(id==h.chosen)"（选定）" else "") }.joinToString("、"))
                Space();HorizontalDivider(color=Line)
            }
        }
        "反馈与偏好"->{
            val meals=s.me.meals
            if(meals.isEmpty()) Label("还没有就餐反馈。",13,Grey)
            if(!s.me.lessOil && meals.count{it.note=="太油"}>=2) {
                Label("你有多次“太油”反馈。可以打开其中一条预览少油排序，确认前不改变偏好。",13,Jade)
            }
            meals.sortedByDescending{it.day}.forEach {m->
                Section(m.name,"编辑"){s.record(s.menu.find{it.id==m.offer},m)}
                Label(listOf(m.day,m.period,m.rating,m.note,m.action.ifEmpty{"仅记录"}).filter{it!=""}.joinToString(" · "),12,Grey)
                if(m.action!="")Label("撤回这项偏好",12,Jade,true,Modifier.clickable{
                    s.update(s.me.put(m.copy(action="")),"已撤回这项偏好");s.modal=""
                }.padding(vertical=9.dp))
                HorizontalDivider(color=Line)
            }
        }
    }
}

@Composable private fun ProfileForm(s:AppState) {
    var p by remember{mutableStateOf(s.me.profile)}
    var budget by remember{mutableStateOf(p.budget?.toString().orEmpty())}
    Label("自填信息 · 可跳过。留空代表未知，反馈建议需单独确认。",12,Grey)
    Section("校区与常用食堂")
    Options(listOf("粤海","丽湖"),setOf(p.campus)){p=p.copy(campus=it,place="")}
    Space(9)
    val places=s.menu.filter { it.kind=="校内" && it.campus==p.campus }.map{it.place}.distinct()
    Options(listOf("不指定")+places,setOf(p.place.ifBlank{"不指定"})){p=p.copy(place=if(it=="不指定")"" else it)}
    Section("每餐预算");SmallField(budget,"选填，1 至 500 元"){budget=it.filter(Char::isDigit).take(3)}
    Section("偏好辣度")
    Options(listOf("不辣","微辣","爱辣"),setOf(p.spice)){p=p.copy(spice=if(p.spice==it)"" else it)}
    Section("喜欢的口味")
    Options(flavors,p.likes){p=p.copy(likes=it.toggledIn(p.likes))}
    Section("明确不吃")
    Options(allergens,p.avoids){p=p.copy(avoids=it.toggledIn(p.avoids))}
    Space()
    Label("设置常用食堂后只看该处本餐已核实的菜。未指定时可先体验样例。",12,Grey)
    Space()
    Row(horizontalArrangement=Arrangement.spacedBy(12.dp)){
        Action("清空选项",Modifier.weight(1f),false){p=Profile();budget=""}
        Action("保存档案",Modifier.weight(1f),enabled=budget==""||budget.toIntOrNull() in 1..500){
            s.update(s.me.copy(profile=p.copy(budget=budget.toIntOrNull())),"已保存档案")
            s.set(s.filters.forNextDay(p));s.modal=""
        }
    }
}

@Composable private fun MealForm(s:AppState) {
    val old=s.edit;val o=s.active
    var m by remember { mutableStateOf(old?:Meal(offer=o?.id.orEmpty(),name=o?.name.orEmpty(),location=o?.location.orEmpty(),
        price=o?.price,day=s.day.toString(),period=s.filters.period,source=if(o==null)"手动录入" else if(o.demo)"教学样例" else "公开目录")) }
    var date by remember {mutableStateOf(m.day)}
    var confirm by remember {mutableStateOf(false)}
    var remove by remember {mutableStateOf(false)}
    var keepExclusions by remember { mutableStateOf(true) }
    if(remove) {
        Label("删除后将重新计算相关偏好和统计。");Space()
        Action("确认删除",Modifier.fillMaxWidth()) {s.update(s.me.copy(meals=s.me.meals.filterNot{it.id==m.id}),"已删除记录");s.modal=""}
        return
    }
    if(confirm){
        Label(m.name,16,strong=true);Space()
        Label(listOf(m.day,m.period,m.location,m.source,m.rating,m.note,m.action.ifEmpty{"仅记录"}).filter{it!=""}.joinToString(" · "))
        if(m.comment.isNotBlank()) Label(m.comment,13)
        Space()
        Label("确认实际吃过后，才会进入本人的就餐记录。",12,Grey)
        val temporary=s.filters.exclude-s.me.profile.avoids
        if(temporary.isNotEmpty() && s.filters.finishesMeal(m,old,s.day)) {
            Space()
            Label("本餐避开"+temporary.joinToString("、")+"，保存后是否继续避开？",12,Ink,true)
            Space(6)
            val choices=listOf("继续避开","仅本餐避开")
            Options(choices,setOf(choices[if(keepExclusions)0 else 1])) {keepExclusions=it==choices[0]}
        }
        val preview=mealPreview(s.menu,s.filters,s.me,s.day,m,old,keepExclusions)
        if(m.action.isNotEmpty() || !old?.action.isNullOrEmpty()) {
            Space()
            Label("本餐试算 · 不计跳过、已浏览和选定",12,Grey)
            Label(preview.trial.description(s.me.profile),12,Grey)
            Label((preview.before?.item?.name?:"无匹配")+" → "+(preview.after?.item?.name?:"无匹配"),14,Jade,true)
            val after=preview.after
            Label(if(after==null)"没有符合全部条件的菜" else
                (if(preview.before?.item?.id==after.item.id)"首选未变 · " else "新首选 · ")+
                after.reasons.joinToString("、"),12,Grey)
        }
        Space()
        if(preview.savedFilters!=null) {
            Label("保存后结束本餐，清空跳过和已选，恢复默认条件",12,Ink,true)
            Label(preview.savedFilters.description(s.me.profile),12,Grey)
            val top=preview.savedTop
            Label(if(top==null)"当前目录下没有匹配项，更新供应后请重新查看。"
                else "按当前目录预计首选 "+top.item.name+" · "+top.reasons.joinToString("、"),12,Jade)
        } else {
            Label("本次记餐保留当前筛选。若原选择不再符合条件，需重新选择。",12,Grey)
        }
        Space()
        Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
            Action("回去修改",Modifier.weight(1f),false){confirm=false}
            Action("确认保存",Modifier.weight(1f)){
                preview.savedFilters?.let { s.set(it) }
                s.update(s.me.put(m),"已保存就餐记录")
                s.modal=""
            }
        }
        return
    }
    if(o==null)SmallField(m.name,"填写或长按粘贴菜名"){m=m.copy(name=it.take(80))}
    else Label(o.name+"　"+o.location,14,strong=true)
    Space();SmallField(date,"日期 YYYY-MM-DD"){date=it.take(10)}
    val validDate=runCatching{LocalDate.parse(date)<=s.day}.getOrDefault(false)
    if(!validDate) Label("请输入不晚于今天的有效日期",12,Orange)
    Space();Options(periods,setOf(m.period)){m=m.copy(period=it)}
    Section("吃完感觉怎么样？")
    Options(listOf("喜欢","一般","不喜欢"),setOf(m.rating)){m=m.copy(rating=if(it==m.rating)"" else it)}
    Space(8);Options(listOf("太油","太辣","分量少","刚刚好"),setOf(m.note)){
        m=m.copy(note=if(it==m.note)"" else it)
    }
    Space(8);SmallField(m.comment,"随手记一句（选填）"){m=m.copy(comment=it.take(120))}
    Section("这条反馈如何使用？")
    Options(listOfNotNull("仅记录",if(m.offer!="")"只避开这道菜" else null,"以后少油"),setOf(m.action.ifBlank{"仅记录"})){
        m=m.copy(action=if(it=="仅记录")"" else it)
    }
    Space()
    Action("预览就餐记录",Modifier.fillMaxWidth(),enabled=m.name.isNotBlank()&&validDate) {
        m=m.copy(name=m.name.trim(),day=date);confirm=true
    }
    if(old!=null){ Space();Action("删除记录",Modifier.fillMaxWidth(),false){remove=true} }
}
