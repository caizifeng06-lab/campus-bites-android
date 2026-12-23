package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.Undo
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.foundation.selection.selectable
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

@Composable
private fun HomeLink(text: String, b: Bites, icon: ImageVector? = null, label: String = "", action: () -> Unit) {
    OutlinedButton(onClick = action, enabled = !b.busy,shape=RoundedCornerShape(14.dp),
        border=BorderStroke(1.dp,DividerA),colors=ButtonDefaults.outlinedButtonColors(containerColor=Color.White,contentColor=Ink),
        modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics {
            if (label.isNotEmpty()) contentDescription = label
        }, contentPadding = PaddingValues(horizontal = 8.dp, vertical = 6.dp)) {
        if (icon != null) {
            Icon(icon, null, Modifier.size(20.dp))
            Spacer(Modifier.width(6.dp))
        }
        Text(text, style = MaterialTheme.typography.titleSmall)
    }
}

private enum class HomePanel { Results, Filters, Reset, Explore, Spoken }

@Composable
fun Home(b: Bites) {
    val saved=b.completed
    val meal=saved?.lookup(b.me)
    if(saved!=null && meal!=null){
        MealResult(b,saved,meal)
        return
    }
    var panel by remember(b.rank) { mutableStateOf(if(b.spokenReturn!=null)HomePanel.Spoken else HomePanel.Results) }
    var manualDraft by remember(b.rank) { mutableStateOf<MealScope?>(null) }
    LaunchedEffect(b.editingFilters){
        if(b.editingFilters){panel=HomePanel.Filters;b.editingFilters=false}
    }
    val scroll = b.scroll()
    // Preserve the reading position when returning from a detail or cancelled sign-in.
    var last by remember { mutableStateOf(b.rank) }
    LaunchedEffect(b.rank) {
        if (last !== b.rank) {
            scroll.scrollTo(0)
            last = b.rank
        }
    }
    if (panel != HomePanel.Results) {
        val close = { b.spokenReturn=null; manualDraft=null; panel = HomePanel.Results }
        BackHandler { if (!b.busy) close() }
        when(panel){
            HomePanel.Explore -> ExplorePanel(b,close)
            HomePanel.Spoken -> SpokenDialog(b,close){draft->
                manualDraft=draft
                b.error=if(draft==null)"请手动核对本餐条件，尚未应用口语输入" else ""
                panel=HomePanel.Filters
            }
            HomePanel.Filters -> FilterEditor(b,close,manualDraft)
            else -> ResetMeal(b,close)
        }
        if(panel!=HomePanel.Spoken)return
    }
    val rows = b.rank.rows()
    val chosen = b.chosen
    // A confirmation is an independent reading surface. Preserve the previous
    // results position but always show the confirmation heading after editing.
    val visibleScroll = if(chosen!=null)remember(chosen){ScrollState(0)} else scroll
    val featured = chosen ?: rows.firstOrNull()
    val flags = b.cfg.o("flags")
    BoxWithConstraints(Modifier.fillMaxSize()){
        val scale=androidx.compose.ui.platform.LocalDensity.current.fontScale
        val wide = maxWidth >= 560.dp && scale<=1.35f
        val largeText = maxWidth.value / scale < 265f
        val compact=scale<=1.1f && maxWidth<400.dp && maxHeight<750.dp
        val profile=b.me.o("profile")
        val needsProfile=b.member && profileNeedsChoices(profile)
        // Keep the primary choice visible. Move this secondary link below the meal at large scales.
        val inlineProfile=needsProfile && maxWidth.value / scale >= 360f
        val height=when {
            chosen!=null -> 220.dp
            wide -> 202.dp
            compact -> (maxHeight-558.dp).coerceIn(108.dp,150.dp)
            maxWidth<350.dp -> 110.dp
            else -> (maxWidth*.41f).coerceIn(138.dp,188.dp).coerceAtMost((maxHeight-610.dp).coerceAtLeast(120.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(visibleScroll).padding(horizontal=16.dp),
            verticalArrangement=Arrangement.spacedBy(if(compact)3.dp else 6.dp)){
            if(chosen!=null){
                PlanBar("本餐已选",b::clearChoice){if(chosen.isDemoDish())DemoBadge()}
            }else{
                BrandBar(b){panel=HomePanel.Filters}
                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
                    Column(Modifier.weight(1f)){
                        Text(if(largeText)b.f.period else b.f.period+"吃什么？",
                            Modifier.semantics{heading()},style=MaterialTheme.typography.headlineLarge)
                        if(this@BoxWithConstraints.maxWidth>=350.dp && !largeText && !compact){
                            val date=runCatching{java.time.LocalDate.parse(b.f.day)}.getOrNull()
                            Text((date?.let{"${it.monthValue} 月 ${it.dayOfMonth} 日 · "}?:"")+"按本餐条件为你挑选",
                                style=MaterialTheme.typography.bodySmall,color=Muted)
                        }
                    }
                    Image(painterResource(R.drawable.plan_noodle),null,Modifier.size(if(largeText)56.dp else 80.dp,if(compact)36.dp else 56.dp))
                }
                Conditions(b,largeText,inlineProfile,{panel=HomePanel.Spoken},{panel=HomePanel.Explore}){panel=HomePanel.Filters}
                b.priorTrial?.let{before->
                    HomeLink("撤销本次调整",b,Icons.AutoMirrored.Outlined.Undo){b.change(before)}
                }
                if(flags.optBoolean("showNotice") && b.cfg.s("announcement").isNotBlank())
                    HomeNotice(b.cfg.s("announcement"))
            }
            if(featured==null)EmptySelection(b)
            else if(wide && chosen==null){
                Row(Modifier.fillMaxWidth().padding(top=8.dp),horizontalArrangement=Arrangement.spacedBy(20.dp)){
                    Column(Modifier.weight(1.1f)){Featured(b,featured,false,height){panel=HomePanel.Filters}}
                    Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(8.dp)){
                        Alternatives(b,rows,featured)
                    }
                }
            }else{
                Column(Modifier.fillMaxWidth(),verticalArrangement=Arrangement.spacedBy(10.dp)) {
                    Featured(b,featured,chosen!=null,height,compact){panel=HomePanel.Filters}
                }
                if(chosen==null) Alternatives(b,rows,featured)
            }
            if(b.rank.s("ingredientHint").isNotEmpty())Text(b.rank.s("ingredientHint"),
                color=Muted,style=MaterialTheme.typography.bodySmall)
            if(chosen==null){
                HorizontalDivider()
                if(needsProfile && profile.s("onboardingState").isEmpty()){
                    ChoiceGroup{
                        Text("常用口味还没填",style=MaterialTheme.typography.bodySmall,color=Muted)
                        HomeLink("不再提醒",b){
                            b.save("profile",obj("onboardingState" to "skipped"),"已关闭提醒",Route.Home)
                        }
                    }
                }
                ChoiceGroup{
                    if(needsProfile && !inlineProfile)HomeLink("补充口味",b){b.go(Route.Profile)}
                    HomeLink(if(b.f.yesterday)"取消排除昨天" else "排除昨天",b){b.go(Route.Yesterday)}
                    HomeLink("重置本餐",b){panel=HomePanel.Reset}
                    HomeLink("回到当前餐次",b){b.retryClock()}
                    HomeLink("口味档案",b){b.go(Route.Profile)}
                    HomeLink("最近记录",b){b.go(Route.Records)}
                }
            }
            ChoiceGroup{
                HomeLink("刷新",b,Icons.Outlined.Refresh){b.refresh()}
                if(b.undoId.isNotEmpty()) HomeLink("撤销修改",b,Icons.AutoMirrored.Outlined.Undo){b.undo()}
                if(!b.member)HomeLink("退出",b){b.logout()}
            }
            Spacer(Modifier.height(10.dp))
        }
    }
}

private fun profileNeedsChoices(profile:J):Boolean =
    profile.s("onboardingState")!="completed" &&
    profile.s("campus").isBlank() && profile.s("place").isBlank() &&
    profile.limitCents()==null && profile.strings("likes").isEmpty() &&
    profile.strings("avoids").isEmpty() && profile.s("spice").isBlank() &&
    !profile.optBoolean("strictNoSpice")

@Composable
private fun Conditions(b:Bites,largeText:Boolean,inlineProfile:Boolean,spoken:()->Unit,explore:()->Unit,edit:()->Unit){
    val f=b.f
    val effective=b.rank.o("effective")
    val origin=when(effective.s("budgetSource")){
        "meal"->"仅本餐"
        "profile"->"常用预算"
        else->"默认预算"
    }
    val profile=b.me.o("profile")
    val text=buildList{
        if(effective.s("place").isNotEmpty())add(effective.s("place").placeText())
        if(effective.s("strictSource")=="profile")add("档案 · 完全不吃辣")
        else if(f.strict)add("仅确认不辣")
        if(f.yesterday)add("排除昨天已吃")
        if(f.yesterdayPlace){
            add("排除昨天已知门店")
            if(effective.i("unknownYesterdayPlaces")>0)add("有 "+effective.i("unknownYesterdayPlaces")+" 笔门店不明，无法排除")
        }
        if(f.softLikes.isNotEmpty())add("优先"+f.softLikes.joinToString("、"))
        if(f.avoidCategories.isNotEmpty())add("排除"+f.avoidCategories.joinToString("、"))
        if(f.explore){
            if(f.lockTag.isNotEmpty())add("保留"+f.lockTag)
            val n=b.rank.o("exploration").i("samples")
            add(if(n==0)"近 30 日暂无记录" else "参考近 30 日 $n 餐")
            add("符合 "+b.rank.i("total")+" 道")
        }
        if(profile.strings("avoids").isNotEmpty())add("长期避"+profile.strings("avoids").joinToString("、"))
        if(f.exclude.isNotEmpty())add("本餐避"+f.exclude.joinToString("、"))
    }
    Row(Modifier.fillMaxWidth().heightIn(min=48.dp).clip(RoundedCornerShape(15.dp))
        .background(Color.White).border(1.dp,DividerA,RoundedCornerShape(15.dp))
        .clickable(enabled=!b.busy,role=Role.Button,onClick=spoken)
        .semantics{contentDescription="一句话选餐"}.padding(horizontal=13.dp),
        verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
        AiSpark(Modifier.size(17.dp))
        Text("说说你想吃什么…",Modifier.weight(1f),style=MaterialTheme.typography.bodyMedium,color=Muted)
        Icon(Icons.AutoMirrored.Outlined.ArrowForward,null,Modifier.size(17.dp),tint=Muted)
    }
    if(largeText){
        Text(effective.amountText()+" 元",style=MaterialTheme.typography.titleSmall)
        Text(origin,style=MaterialTheme.typography.labelSmall,color=Muted)
        HomeLink("调整条件",b,Icons.Outlined.Tune,action=edit)
    }
    BoxWithConstraints(Modifier.fillMaxWidth()){
        val roomy=maxWidth>=350.dp && LocalDensity.current.fontScale<=1.08f
        FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
            if(!largeText)ConditionChip("¥"+effective.amountText()+" 以内",Icons.Outlined.AccountBalanceWallet,
                "本餐条件 · "+origin,true,!b.busy,roomy,edit)
            if("清淡" in b.cfg.strings("tags") || f.light)
                ConditionChip("清淡点",Icons.Outlined.Eco,"清淡点",f.light,!b.busy,roomy){
                    b.change(f.copy(light=!f.light,previous="",action="rank",seen=emptySet()))
                }
            if(!largeText)ConditionChip("筛选",Icons.Outlined.Tune,"调整条件",text.isNotEmpty(),!b.busy,roomy,edit)
            ConditionChip("尝鲜",Icons.Outlined.Shuffle,"换口味",f.explore,!b.busy,roomy,explore)
        }
    }
    if(inlineProfile)HomeLink("补充口味",b){b.go(Route.Profile)}
    if(text.isNotEmpty())Text(text.joinToString(" · "),color=Muted,style=MaterialTheme.typography.bodySmall)
    if(f.skipped.isNotEmpty())Row(verticalAlignment=Alignment.CenterVertically){
        Text("已跳过 "+f.skipped.size+" 道",Modifier.weight(1f),style=MaterialTheme.typography.bodySmall)
        HomeLink("撤销跳过",b,Icons.AutoMirrored.Outlined.Undo){b.undoSkip()}
    }
}

@Composable
private fun ConditionChip(text:String,icon:ImageVector,description:String,selected:Boolean,enabled:Boolean,
                          roomy:Boolean,action:()->Unit){
    val shape=RoundedCornerShape(22.dp)
    Box(Modifier.sizeIn(minHeight=48.dp,minWidth=48.dp).clip(shape)
        .selectable(selected,enabled=enabled,role=Role.Button,onClick=action)
        .semantics{contentDescription=description},contentAlignment=Alignment.Center){
        Row(Modifier.background(if(selected)Mint else Color.White,shape)
            .border(1.dp,if(selected) Color(0xFFE9CBB9) else DividerA,shape)
            .padding(horizontal=if(roomy)10.dp else 7.dp,vertical=7.dp),
            verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(5.dp)){
            val tint=if(selected)Spice else Ink
            if(roomy)Icon(icon,null,Modifier.size(16.dp),tint=tint)
            Text(text,style=MaterialTheme.typography.labelMedium,color=tint,fontWeight=FontWeight.SemiBold)
        }
    }
}

@Composable
private fun HomeNotice(text:String){
    Text(text,Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(12.dp)).padding(12.dp),
        color=Ink,style=MaterialTheme.typography.bodyMedium)
}

private val replacementLabels=setOf("同窗口替换","换到其他窗口","窗口待核实")

private fun brief(b:Bites,item:J):String{
    if(item.s("shortReason").isNotBlank())return item.s("shortReason")
    val budget=b.rank.o("effective").limitCents()?:0
    val delta=budget-item.i("priceCents")
    val price=when{
        delta>0->"比预算少 "+obj("priceCents" to delta).money().drop(1)+" 元"
        delta==0->"正好在 "+yuan(budget)+" 元上限"
        else->"请重新核对价格"
    }
    val fact=item.strings("reasons").firstOrNull{it!="预算内" && it !in replacementLabels}
    return listOfNotNull(fact,price).joinToString("，")
}

@Composable
private fun DishImage(item:J,modifier:Modifier,height:Dp,enabled:Boolean=true){
    val photo=if(enabled)item.authorizedPhoto(photoTime(item.optJSONObject("media"))) else null
    if(photo!=null)CloudPhoto(photo,modifier.height(height))
    else Box(modifier.heightIn(min=height).background(Color(0xFFF7EFE3),RoundedCornerShape(12.dp)),
        contentAlignment=Alignment.Center){
        Column(horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(6.dp)){
            Icon(Icons.Outlined.HideImage,null,tint=Muted)
            Text(if(item.s("category").isBlank())"暂无菜图" else item.s("category")+" · 暂无菜图",style=MaterialTheme.typography.labelSmall,color=Muted)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ItemActions(b:Bites,item:J,close:()->Unit){
    val name=item.s("name")
    ModalBottomSheet(onDismissRequest=close) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal=16.dp),
            verticalArrangement=Arrangement.spacedBy(8.dp)){
            Text(name,style=MaterialTheme.typography.headlineSmall)
            Secondary("卖完了，换一道",Modifier.fillMaxWidth(),!b.busy){close();b.skip(item)}
            Secondary("避雷",Modifier.fillMaxWidth(),!b.busy){close();b.go(Route.Block,item)}
            if(b.f.explore) {
                Secondary("暂不感兴趣",Modifier.fillMaxWidth(),!b.busy){
                    close();b.change(b.f.copy(skipped=(b.f.skipped+item.id()).distinct(),previous="",action="rank"))
                }
                Secondary("吃过了",Modifier.fillMaxWidth(),!b.busy){close();b.go(Route.Eat,item)}
                Secondary("回到熟悉模式",Modifier.fillMaxWidth(),!b.busy){close();b.change(b.f.exploring(false))}
            }
            Secondary("取消",Modifier.fillMaxWidth(),action=close)
            Spacer(Modifier.height(18.dp))
        }
    }
}

@Composable
private fun SelectedMeal(b:Bites,item:J,height:Dp,photo:Boolean,adjust:()->Unit){
    val canSave=!b.busy && b.uncertain==null
    PlanCard{
        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
            Icon(Icons.Outlined.CheckCircle,null,tint=Jade)
            Text("这餐选好了",style=MaterialTheme.typography.titleMedium,color=Spice)
        }
        Spacer(Modifier.height(10.dp))
        DishImage(item,Modifier.fillMaxWidth(),height,photo)
        Row(Modifier.fillMaxWidth().padding(vertical=12.dp),verticalAlignment=Alignment.CenterVertically){
            Text(item.s("name"),Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.headlineSmall)
            Text(item.mealPrice(),style=MaterialTheme.typography.headlineSmall,color=Jade)
        }
        Row(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(14.dp)).padding(12.dp),
            verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
            Icon(Icons.Outlined.Place,null,tint=Jade)
            Column{
                Text(item.s("place").placeText(),style=MaterialTheme.typography.titleSmall,color=Spice)
                Text(listOf(item.s("floor"),item.s("stall"),item.s("spec")).filter{it.isNotBlank()}.joinToString(" · "),
                    style=MaterialTheme.typography.bodySmall,color=Muted)
            }
        }
        Text("已选好，未下单。尚未记餐，吃过后再确认。",Modifier.padding(vertical=10.dp),color=Muted,style=MaterialTheme.typography.bodySmall)
        Secondary("取消选定",Modifier.fillMaxWidth(),!b.busy){b.clearChoice()}
    }
    PlanCard(padding=8.dp){
        AccountLine("吃过了，记一餐",Icons.Outlined.EditNote,"确认后才加入就餐记录",enabled=canSave){b.recordNow(item)}
        HorizontalDivider()
        AccountLine("一起吃",Icons.Outlined.Group,"找共同食堂，各自选菜",enabled=!b.busy){b.go(Route.Room)}
    }
    ChoiceGroup{
        HomeLink("记餐并反馈",b){b.go(Route.Eat,item)}
        HomeLink("调整条件",b,Icons.Outlined.Tune,action=adjust)
        HomeLink("卖完了，换一道",b){b.skip(item)}
        HomeLink("详情",b){b.go(Route.Detail,item)}
        HomeLink(if(item.id() in b.me.strings("favorites"))"已收藏" else "收藏",b){b.go(Route.Favorite,item)}
        HomeLink("避雷",b){b.go(Route.Block,item)}
    }
    RatingEntry(b,item.optJSONObject("ratingSummary"),item.id(),compact=true)
    RatingEntry(b,item.optJSONObject("placeRatingSummary"),item.s("placeId"),place=true,compact=true)
    Text(if(item.isCourseQuote())(listOf(item.s("period"))+item.strings("tags")).joinToString(" · ") else
        listOf(item.s("period"),stampTime(item.optLong("verifiedAt"),b.cfg)+" 核实").filter{it.isNotBlank()}.joinToString(" · "),
        color=Muted,style=MaterialTheme.typography.bodySmall)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Featured(b:Bites,item:J,chosen:Boolean,height:Dp,compact:Boolean=false,adjust:()->Unit){
    val flags=b.cfg.o("flags")
    val photo=flags.optBoolean("showImages") && b.cfg.s("imageMode")!="none" &&
        item.authorizedPhoto(photoTime(item.optJSONObject("media")))!=null
    if(chosen){SelectedMeal(b,item,height,photo,adjust);return}
    val favorite=item.id() in b.me.strings("favorites")
    var more by remember(item){mutableStateOf(false)}
    val name=item.s("name")
    if(more)ItemActions(b,item){more=false}
    val large=LocalDensity.current.fontScale>=1.4f
    PlanCard(Modifier.testTag("featured"),padding=0.dp){
        Box{
            DishImage(item,Modifier.fillMaxWidth(),height,photo)
            Row(Modifier.padding(12.dp).background(Color(0xFFFFE0A1),RoundedCornerShape(10.dp))
                .padding(horizontal=9.dp,vertical=5.dp),verticalAlignment=Alignment.CenterVertically,
                horizontalArrangement=Arrangement.spacedBy(5.dp)){
                AiSpark(Modifier.size(15.dp),Color(0xFF70401C))
                Text("本餐推荐",style=MaterialTheme.typography.labelMedium,color=Color(0xFF643714))
            }
            Column(Modifier.align(Alignment.TopEnd).padding(6.dp)){
                RoundAction(if(favorite)Icons.Outlined.Favorite else Icons.Outlined.FavoriteBorder,
                    name+if(favorite)" · 已收藏" else " · 收藏",!b.busy){b.go(Route.Favorite,item)}
                RoundAction(Icons.Outlined.MoreHoriz,"更多操作",!b.busy){more=true}
            }
        }
        Column(Modifier.padding(start=14.dp,end=14.dp,bottom=if(compact)8.dp else 12.dp)){
            if(compact){
                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
                    horizontalArrangement=Arrangement.spacedBy(6.dp)){
                    Column(Modifier.weight(1f).heightIn(min=56.dp)
                        .clickable(enabled=!b.busy,role=Role.Button){b.go(Route.Detail,item)}
                        .semantics{contentDescription="$name · 详情"},verticalArrangement=Arrangement.spacedBy(5.dp)){
                        FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                            Text(name,Modifier.semantics{heading()},style=MaterialTheme.typography.headlineSmall)
                            Text("详情",Modifier.align(Alignment.CenterVertically).background(Oat,RoundedCornerShape(8.dp))
                                .padding(horizontal=6.dp,vertical=3.dp),style=MaterialTheme.typography.labelMedium)
                        }
                        Text(item.location().replace("（演示）",""),style=MaterialTheme.typography.bodySmall,color=Muted)
                    }
                    Column(horizontalAlignment=Alignment.End){
                        Text(item.mealPrice(),Modifier.padding(top=4.dp),style=MaterialTheme.typography.titleMedium,color=Jade)
                        RatingEntry(b,item.optJSONObject("ratingSummary"),item.id(),compact=true,
                            modifier=Modifier.widthIn(max=130.dp))
                    }
                }
            }else{
                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    Row(Modifier.weight(1f),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    Text(name,Modifier.weight(1f,fill=false).semantics{heading()},style=MaterialTheme.typography.headlineSmall.copy(lineBreak=LineBreak.Heading))
                    Box(Modifier.sizeIn(minWidth=48.dp,minHeight=48.dp).clickable(role=Role.Button,enabled=!b.busy){b.go(Route.Detail,item)}
                        .semantics{contentDescription="$name · 详情"},contentAlignment=Alignment.Center){
                        Text("详情",Modifier.background(Oat,RoundedCornerShape(9.dp)).padding(horizontal=10.dp,vertical=5.dp),
                            style=MaterialTheme.typography.labelMedium)
                    }
                    }
                    Text(item.mealPrice(),style=MaterialTheme.typography.headlineSmall,color=Jade)
                }
                if(large){
                    Text(item.location(),style=MaterialTheme.typography.bodySmall,color=Muted)
                    RatingEntry(b,item.optJSONObject("ratingSummary"),item.id(),compact=true)
                }else Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
                    Text(item.location(),Modifier.weight(1f),style=MaterialTheme.typography.bodySmall,color=Muted)
                    RatingEntry(b,item.optJSONObject("ratingSummary"),item.id(),compact=true,modifier=Modifier.widthIn(max=147.dp))
                }
            }
            item.strings("reasons").firstOrNull{it in replacementLabels}?.let{Text(it,color=Jade,style=MaterialTheme.typography.titleSmall)}
            if(flags.optBoolean("showReasons"))ReasonLink(b,item,adjust)
            Spacer(Modifier.height(8.dp))
            BoxWithConstraints(Modifier.fillMaxWidth()){
                val narrow=maxWidth<290.dp || LocalDensity.current.fontScale>1.12f
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp)){
                    MealAction("就吃这个",Modifier.weight(if(large || narrow)4f/3f else 2f),!b.busy,true,large || narrow){b.choose(item)}
                    MealAction("换一道",Modifier.weight(1f),!b.busy,false,large || narrow){b.batch(onlyFirst=true)}
                }
            }
        }
    }
}

@Composable
internal fun ReasonLink(b:Bites,item:J,adjust:()->Unit){
    var visible by remember(item){mutableStateOf(false)}
    Row(Modifier.fillMaxWidth().heightIn(min=48.dp).background(Mint,RoundedCornerShape(11.dp))
        .clickable(enabled=!b.busy){visible=true}.semantics{
            contentDescription="为什么推荐"+item.s("name")
        }.padding(horizontal=12.dp,vertical=7.dp),verticalAlignment=Alignment.CenterVertically){
        val reason=brief(b,item)
        val display=if(b.f.action=="replace")reason.substringAfter(" · ") else reason
        AiSpark(Modifier.size(17.dp))
        Spacer(Modifier.width(6.dp))
        Text(display,Modifier.weight(1f),color=Spice,style=MaterialTheme.typography.titleSmall.copy(lineBreak=LineBreak.Heading))
        Spacer(Modifier.width(6.dp))
        Icon(Icons.Outlined.ChevronRight,null,Modifier.size(16.dp),tint=Spice)
    }
    if(visible) ReasonDialog(b,item,{visible=false},adjust)
}

@Composable
internal fun ReasonDialog(b:Bites,item:J,close:()->Unit,adjust:()->Unit){
    val effective=b.rank.o("effective")
    val source=when(effective.s("budgetSource")){
        "meal"->"本餐上限"
        "profile"->"档案预算"
        else->"默认预算"
    }
    val factors=item.rows("factors")
    AlertDialog(onDismissRequest=close,title={Text("为什么选这道",style=MaterialTheme.typography.titleLarge)},
        text={
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
                verticalArrangement=Arrangement.spacedBy(10.dp)){
                Text(item.s("name")+" · "+item.mealPrice(),style=MaterialTheme.typography.titleMedium)
                Text(brief(b,item))
                val difference=item.s("whyAhead")
                if(difference.isNotBlank()){
                    if(b.rank.i("total")>1)Text("和另一道比",style=MaterialTheme.typography.titleMedium)
                    Text(difference)
                }
                if(item.strings("whyDetails").isEmpty())factors.firstOrNull { it.optBoolean("promoted") && it.i("withoutRank")>item.i("rank") }?.let{
                    Text(it.s("label")+" · 去掉这项会排第 "+it.i("withoutRank"),color=Jade)
                }
                var details by remember(item){mutableStateOf(false)}
                TextButton({details=!details}){Text(if(details)"收起参考信息" else "查看参考信息")}
                if(details){
                item.strings("whyDetails").distinct().forEach{Text(it)}
                Text(source+" "+effective.amountText()+" 元 · "+b.f.period)
                val avoids=effective.strings("avoids")
                if(avoids.isNotEmpty())Text("已排除含有 "+avoids.joinToString("、")+" 或配料不明的菜")
                if(effective.optBoolean("strict"))Text(if(item.isCourseQuote())"只看标注不辣的菜" else "只看已核实不辣的菜")
                if(effective.optBoolean("light"))Text("只看清淡的菜")
                if(effective.optBoolean("yesterday"))
                    Text("已按昨天的 "+b.rank.i("yesterdayRecords")+" 条就餐记录排除重复")
                HorizontalDivider()
                if(b.f.action=="replace")Text("卖完换菜先找同窗口，再比较价格。")
                else{
                    Text("共 "+b.rank.i("total")+" 道符合条件 · 当前第 "+item.i("rank"))
                    val comparison=item.o("comparison")
                    if(item.strings("whyDetails").isEmpty() && comparison.s("key")=="recent")Text(
                        "近期吃过的菜会少推荐。不考虑近期记录，这道会排第 "+comparison.i("withoutRank"),
                        style=MaterialTheme.typography.bodySmall,color=Muted)
                    if(item.strings("whyDetails").isEmpty())factors.forEach{factor->
                        val origin=when(factor.s("source")){
                            "profile"->"口味档案"
                            "favorites"->"收藏"
                            "feedback"->"已确认的反馈"
                            "meals"->"近期记录"
                            "campus"->"校区运营"
                            "reviews"->"公开评价"
                            else->"其他依据"
                        }
                        if(factor.s("label").isNotBlank())Text(origin+" · "+factor.s("label"))
                    }
                    if(factors.isEmpty())Text("匹配程度相同时，优先选价格较低的菜。",style=MaterialTheme.typography.bodySmall,color=Muted)
                }
                }
                if(b.member && factors.any{it.s("source")=="feedback" && it.s("key")=="lessOil"}){
                    val sources=b.feedbackSources()
                    ActiveFeedback(b,sources,sources.oil,onSubmitted=close)
                }
                ChoiceGroup{
                    HomeLink("调整本餐",b){close();adjust()}
                    if(b.member){
                        HomeLink("口味档案",b){close();b.go(Route.Profile)}
                        if(factors.any{it.s("source")=="feedback"})HomeLink("查看反馈来源",b){close();b.go(Route.Feedback)}
                        if(factors.any{it.s("source")=="favorites"})HomeLink("管理收藏",b){close();b.go(Route.Marks)}
                        if(b.undoId.isNotEmpty())HomeLink("撤销上次修改",b){close();b.undo()}
                    }
                }
            }
        },confirmButton={TextButton(close){Text("收起依据")}})
}

@Composable
private fun Alternatives(b:Bites,rows:List<J>,featured:J){
    if("备选" !in b.cfg.strings("homeSections"))return
    val others=rows.filterNot{it.id()==featured.id()}.take(2)
    if(others.isEmpty())return
    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){
        Text("其他选择",Modifier.weight(1f),style=MaterialTheme.typography.titleMedium)
        HomeLink("换一批",b,Icons.Outlined.Shuffle){b.batch()}
    }
    others.forEach{item->
        val name=item.s("name")
        val large=LocalDensity.current.fontScale>=1.35f
        val show=b.cfg.o("flags").optBoolean("showImages") && b.cfg.s("imageMode")!="none"
        PlanCard(padding=8.dp){
            BoxWithConstraints(Modifier.fillMaxWidth()){
                val short=maxWidth<335.dp
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(if(short)6.dp else 10.dp),verticalAlignment=Alignment.CenterVertically){
                    DishImage(item,Modifier.width(if(short)62.dp else if(large)68.dp else 92.dp).clickable(role=Role.Button,
                        onClickLabel="$name · 详情",enabled=!b.busy){b.go(Route.Detail,item)},92.dp,show)
                    Column(Modifier.weight(1f)){
                        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
                            horizontalArrangement=Arrangement.spacedBy(4.dp)){
                            Column(Modifier.weight(1f).heightIn(min=48.dp).clickable(enabled=!b.busy,role=Role.Button,
                                onClickLabel="$name · 详情"){b.go(Route.Detail,item)},
                                verticalArrangement=Arrangement.spacedBy(6.dp,Alignment.CenterVertically)){
                                Text(name,style=MaterialTheme.typography.titleSmall)
                                val window=listOf(item.s("stall"),item.s("spec")).filter{it.isNotBlank()}.joinToString(" · ")
                                Text(if(window.isNotBlank() && featured.s("place")==item.s("place") &&
                                    featured.s("floor")==item.s("floor"))window else item.location(),
                                    style=MaterialTheme.typography.labelSmall,color=Muted)
                            }
                            Text(item.mealPrice(),style=MaterialTheme.typography.titleSmall,color=Jade)
                        }
                        if(!large)AlternativeActions(b,item,featured)
                    }
                }
            }
            if(large)AlternativeActions(b,item,featured)
        }
    }
}

@Composable
private fun AlternativeActions(b:Bites,item:J,featured:J){
    FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(5.dp)){
        RatingEntry(b,item.optJSONObject("ratingSummary"),item.id(),compact=true)
        HomeLink("比较",b,label="与 "+item.s("name")+" 比较"){b.compare(featured,item)}
        Button({b.choose(item)},Modifier.heightIn(min=48.dp).semantics{contentDescription="选 "+item.s("name")},
            enabled=!b.busy,shape=RoundedCornerShape(12.dp),contentPadding=PaddingValues(horizontal=8.dp)){
            Text("选这道",style=MaterialTheme.typography.titleSmall)
        }
    }
}

@Composable
private fun EmptySelection(b: Bites) {
    val state = b.rank.s("state")
    val reasons = b.rank.o("failures")
    val raised = b.rank.o("suggestion")
    Column(Modifier.fillMaxWidth().padding(vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Icon(Icons.Outlined.Info, null, Modifier.size(24.dp), tint = Jade)
        Text(b.rank.s("message").ifBlank { b.cfg.o("empty").s(state) },
            Modifier.semantics { liveRegion = LiveRegionMode.Polite }, style = MaterialTheme.typography.titleMedium)
        if (state == "filtered") {
            val detail = b.rank.strings("reasons").filter { reasons.i(it) > 0 }
            if (detail.isNotEmpty() && b.cfg.o("flags").optBoolean("showReasons"))
                Text(detail.joinToString("  ·  ") { it + " " + reasons.i(it) }, color = Muted,
                    style = MaterialTheme.typography.bodySmall)
            val budget = raised.limitCents()?:0
            val current=b.rank.o("effective").limitCents()?:0
            if (budget > current && current>0) {
                val delta=yuan(budget-current)
                val added=raised.rows("added").ifEmpty{listOf(raised)}
                Text("预算加 $delta 元 · 新增 "+raised.optInt("addedCount",1)+" 道",style=MaterialTheme.typography.titleMedium)
                TrialRows(added)
                Primary("调到 ${yuan(budget)} 元", Modifier.fillMaxWidth(), !b.busy) {
                    b.change(b.f.withLimit(budget),trial=true)
                }
            }
            b.rank.rows("trials").forEach{trial->
                val option=when(trial.s("key")){
                    "place"->"不限食堂" to b.f.copy(place="")
                    "light"->"取消清淡筛选" to b.f.copy(light=false)
                    else->null
                }
                if(option!=null){
                    Text(option.first+" · 新增 "+trial.i("addedCount")+" 道",style=MaterialTheme.typography.titleMedium)
                    TrialRows(trial.rows("added"))
                    Secondary(option.first,Modifier.fillMaxWidth(),!b.busy){b.change(option.second,trial=true)}
                }
            }
            if(b.rank.rows("trials").isNotEmpty())
                Text("试算不会修改本餐，调整后仍会避开忌口。",style=MaterialTheme.typography.bodySmall,color=Muted)
        }
        if (state == "exhausted") Primary("重新开始", Modifier.fillMaxWidth(), !b.busy) {
            b.change(b.f.copy(seen = emptySet(), action = "rank", previous = ""))
        }
        Secondary("查看参考菜单", Modifier.fillMaxWidth(), !b.busy) { b.go(Route.Discover) }
    }
}

@Composable
private fun TrialRows(items:List<J>){
    items.forEach{row->
        Column(verticalArrangement=Arrangement.spacedBy(6.dp)) {
            Text(row.s("name")+" · "+row.mealPrice(),style=MaterialTheme.typography.bodyMedium)
            if(row.location().isNotBlank())Text(row.location(),color=Muted,style=MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
private fun ExplorePanel(b:Bites,close:()->Unit){
    val scope=b.f
    val first=b.rank.rows().firstOrNull()
    val tags=(first?.strings("tags").orEmpty()+scope.lockTag)
        .distinct().filter{it.isNotBlank() && it in b.cfg.strings("tags")}
    var tag by remember{mutableStateOf(scope.lockTag)}
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
        verticalArrangement=Arrangement.spacedBy(10.dp)){
        Row(verticalAlignment=Alignment.CenterVertically){
            Text("换口味",Modifier.weight(1f).semantics{heading()},style=MaterialTheme.typography.headlineSmall)
            HomeLink("取消",b,action=close)
        }
        if(first!=null){
            DishImage(first,Modifier.fillMaxWidth(),154.dp)
            Text(first.s("name")+" · "+first.mealPrice(),style=MaterialTheme.typography.titleMedium)
            Text(first.location(),color=Muted)
        }
        Text("保留喜欢的味道",style=MaterialTheme.typography.titleMedium)
        if(tags.isEmpty())Text("这道菜没有可核实的标签，可以直接尝鲜。",color=Muted)
        ChoiceGroup{
            ChoicePill("不锁定",tag.isEmpty()){tag=""}
            tags.forEach{value-> ChoicePill(value,tag==value){tag=if(tag==value)"" else value}}
        }
        Text("优先换个类别或窗口，预算和忌口照旧。未记录不代表没吃过。",color=Muted)
        if(!b.member || b.me.rows("meals").isEmpty())
            Text("暂无就餐记录，先按本餐条件试试。",color=Muted)
        Primary("试试新口味",Modifier.fillMaxWidth(),!b.busy){
            b.change(scope.exploring(true,tag,first?.id().orEmpty()))
        }
        Secondary("回到熟悉模式",Modifier.fillMaxWidth(),!b.busy){
            if(scope.explore)b.change(scope.exploring(false)) else close()
        }
    }
}

@Composable
private fun FilterEditor(b: Bites, close: () -> Unit, transferred:MealScope?) {
    val initial = b.f
    val cfg = b.cfg
    val fixed = b.me.o("profile").strings("avoids")
    var draft by remember { mutableStateOf(transferred?:initial) }
    var amount by remember { mutableStateOf(draft.limitCents?.let(::yuan).orEmpty()) }
    Column(Modifier.fillMaxSize().imePadding()) {
        Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(rememberScrollState())
            .padding(horizontal = 18.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("调整条件", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
                HomeLink("取消", b, action = close)
            }
            if(transferred!=null)
                Text("已带入识别条件，核对后再应用。",color=Muted,style=MaterialTheme.typography.bodySmall)
            ChoiceLabel("校区")
            ChoiceGroup {
                cfg.strings("campuses").forEach { site ->
                    ChoicePill(site, draft.campus == site) {
                        if (site != draft.campus) draft = draft.copy(campus = site, place = null)
                    }
                }
            }
            ChoiceLabel("餐次")
            ChoiceGroup {
                cfg.strings("periods").forEach { period ->
                    ChoicePill(period, draft.period == period) { draft = draft.copy(period = period) }
                }
            }
            ChoiceLabel("本餐预算", "选定金额仅用于本餐，跟随默认会优先使用常用预算。")
            ChoiceBudget(cfg, amount, true) { amount = it }
            ChoiceLabel("口味要求")
            ChoiceGroup {
                if ("清淡" in cfg.strings("tags") || draft.light)
                    ChoicePill("清淡", draft.light) { draft = draft.copy(light = !draft.light) }
                if ("不辣" in cfg.strings("tags") || draft.strict)
                    ChoicePill("只看已确认不辣", draft.strict) { draft = draft.copy(strict = !draft.strict) }
            }
            ChoiceLabel("本餐忌口", cfg.s("ingredientHint"))
            if (fixed.isNotEmpty()) Text("长期避" + fixed.joinToString("、") + "，可在口味档案里调整。",
                style = MaterialTheme.typography.bodySmall, color = Jade)
            ChoiceGroup {
                (cfg.strings("allergens") + draft.exclude).distinct().forEach { label ->
                    ChoicePill(label, label in draft.exclude || label in fixed, enabled = label !in fixed) {
                        draft = draft.copy(exclude = draft.exclude.toggleChoice(label))
                    }
                }
            }
            if(draft.yesterday || draft.yesterdayPlace || draft.softLikes.isNotEmpty() ||
                draft.avoidCategories.isNotEmpty() || draft.explore){
                ChoiceLabel("其他条件","点按可移除")
                ChoiceGroup{
                    if(draft.yesterday)ChoicePill("排除昨天已吃",true){draft=draft.copy(yesterday=false)}
                    if(draft.yesterdayPlace)ChoicePill("排除昨天门店",true){draft=draft.copy(yesterdayPlace=false)}
                    if(draft.explore)ChoicePill("尝鲜 "+draft.lockTag,true){draft=draft.exploring(false)}
                    draft.softLikes.forEach{v->ChoicePill("优先"+v,true){draft=draft.copy(softLikes=draft.softLikes-v)}}
                    draft.avoidCategories.forEach{v->ChoicePill("排除"+v,true){draft=draft.copy(avoidCategories=draft.avoidCategories-v)}}
                }
            }
            ChoiceLabel("用餐地点")
            ChoicePlace(b.placesFor(draft.campus), draft.place, true) { draft = draft.copy(place = it) }
        }
        if (draft.period != initial.period || draft.campus != initial.campus) {
            Text("切换后会清空选定、跳过和已看列表，保留忌口。",
                Modifier.padding(horizontal = 18.dp).semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.bodySmall, color = Ink)
        }
        Primary("应用条件", Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 8.dp), !b.busy && validAmount(amount)) {
            val want = draft.withLimit(parseFen(amount))
            if (want == initial) close() else {
                val switched = want.period != initial.period || want.campus != initial.campus
                b.change(want.copy(seen = emptySet(), action = "rank", previous = "",
                    skipped = if (switched) emptyList() else initial.skipped,
                    lockTag = if(switched)"" else want.lockTag,anchor = if(switched)"" else want.anchor),
                    trial=transferred!=null,keepDraft=transferred!=null)
            }
        }
    }
}

@Composable
private fun ResetMeal(b: Bites, close: () -> Unit) {
    val temporary = b.f.exclude
    val fixed = b.me.o("profile").strings("avoids")
    Column(Modifier.fillMaxSize().verticalScroll(remember { ScrollState(0) }).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("重置本餐", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
        Text("预算和地点恢复默认，清空本餐选定、跳过、已看和其他临时要求。", color = Muted)
        if (fixed.isNotEmpty()) HomeNotice("长期忌口始终保留 · " + fixed.joinToString("、"))
        if (temporary.isNotEmpty()) Text("本餐忌口 · " + temporary.joinToString("、"),
            style = MaterialTheme.typography.titleMedium)
        Primary("保留本餐忌口并重置", Modifier.fillMaxWidth(), !b.busy) { b.resetScope() }
        if (temporary.isNotEmpty()) Secondary("移除本餐忌口并重置", Modifier.fillMaxWidth(), !b.busy) {
            b.change(MealScope(campus = b.f.campus, day = b.f.day, period = b.f.period))
        }
        HomeLink("取消", b, action = close)
    }
}
