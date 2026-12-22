package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Undo
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.outlined.FactCheck
import androidx.compose.material.icons.automirrored.outlined.Rule
import androidx.compose.material.icons.automirrored.outlined.List
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

@Composable
fun Content(b:Bites){
    when(b.route){
        Route.Home,Route.Yesterday->Home(b)
        Route.Ai->AiPage(b)
        Route.Lists,Route.Plans->ListsPlans(b)
        Route.Room->RoomPage(b)
        Route.Heat->HeatPage(b)
        Route.Profile->Profile(b)
        Route.Photo->PhotoContribution(b,b.target.item)
        Route.Discover,Route.Detail,Route.Compare->Discovery(b)
        Route.Records,Route.Report,Route.Manual,Route.Eat,Route.Feedback->Journal(b)
        Route.Correction,Route.Changes,Route.Review->Moderation(b)
        Route.Groups->Groups(b)
        Route.PlaceReviews,Route.WritePlace,Route.OfferReviews,Route.WriteOffer->PublicReviews(b)
        Route.RatingQueue->RatingQueue(b)
        Route.MyReviews->MyReviews(b)
        Route.Mine->Account(b)
        Route.History,Route.Marks->CollectionPage(b)
        Route.Favorite,Route.Block->ConfirmMark(b)
    }
}

// A meal's own id identifies its receipt, while a directory row's id identifies the offer.
internal fun J.recallPhoto(offer: String, now: Long): J? {
    val boundOffer = if (has("offer")) receiptOfferId() else id()
    if (now <= 0 || offer.isBlank() || boundOffer != offer) return null
    return optJSONObject("media")?.takeIf {
        it.s("status") == "approved" && it.s("offerId") == offer && CloudApi.photoRef(it, now = now) != null
    }
}

@Composable
internal fun RecallThumbnail(row: J, offer: String, size: Dp = 76.dp) {
    if (offer.isBlank()) return
    val photo = row.recallPhoto(offer, photoTime(row.optJSONObject("media")))
    if (photo != null) {
        VisibleThumbnail(size) { CloudPhoto(photo, Modifier.fillMaxSize()) }
    } else MissingMealPhoto()
}

// These scrolling columns keep every row composed. Reserve its space without requesting offscreen photos.
@Composable
internal fun VisibleThumbnail(size: Dp, content: @Composable () -> Unit) {
    var visible by remember { mutableStateOf(false) }
    Box(Modifier.size(size).onGloballyPositioned { visible = !it.boundsInWindow().isEmpty }) {
        if (visible) content()
    }
}

@Composable
internal fun AccountLine(label:String,icon:ImageVector,detail:String="",enabled:Boolean=true,action:()->Unit){
    AccountLine(label, detail, { Icon(icon,null,Modifier.size(21.dp),tint=Jade) },enabled, action)
}

@Composable
private fun AccountLine(label:String,detail:String,leading:@Composable ()->Unit,enabled:Boolean=true,action:()->Unit){
    Row(Modifier.fillMaxWidth().heightIn(min=56.dp).clickable(enabled=enabled,role=Role.Button,onClick=action)
        .padding(vertical=12.dp,horizontal=4.dp),verticalAlignment=Alignment.CenterVertically,
        horizontalArrangement=Arrangement.spacedBy(12.dp)){
        leading()
        Column(Modifier.weight(1f)){
            Text(label,style=MaterialTheme.typography.titleMedium,color=Ink)
            if(detail.isNotBlank())Text(detail,style=MaterialTheme.typography.bodySmall,color=Muted)
        }
        Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight,null,Modifier.size(19.dp),tint=Muted)
    }
}
internal fun lastEffect(row:J,rank:J):String {
    val effective=rank.o("effective")
    if(row.s("action")=="只避开这道菜" && effective.rows("avoidedMealSources").any {
        it.s("mealId")==row.id() && it.s("offer")==row.s("offer") && row.s("offer").isNotBlank()
    })return "已按你的选择避开这道菜。"
    if(row.s("action")!="以后少油" || row.id() !in effective.strings("lessOilSources"))
        return "没有将这次反馈用于调整本餐偏好。你可以先试算，再决定是否保存。"
    val top=rank.rows().firstOrNull() ?: return "已启用少油偏好，本餐还没有可比较的候选。"
    val factor=top.rows("factors").firstOrNull{it.s("key")=="lessOil" && it.s("source")=="feedback"}
    return if(top.i("rank")==1 && factor?.optBoolean("promoted")==true && factor.i("withoutRank")>1)
        "优先少油，首选是"+top.s("name")+"。去掉少油偏好，这道菜会排第 "+factor.i("withoutRank")+" 位。"
    else "已启用少油偏好，本餐暂无证据表明它改变了首选。"
}

@Composable
private fun Account(b:Bites){
    val info=b.me
    val maintainer=info.s("role")=="maintainer"
    val scope=info.strings("scopes")
    val profile=info.o("profile")
    val ready=!b.busy && b.uncertain==null
    val last=info.rows("meals").filter { m->m.id().isNotBlank() &&
        (listOf("note","rating","comment").any { m.s(it).isNotBlank() } || m.s("action") in listOf("以后少油","只避开这道菜"))
    }.maxByOrNull{it.optLong("at")}
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal=16.dp),
        verticalArrangement=Arrangement.spacedBy(12.dp)){
        BrandBar(b)
        PlanCard{
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
                horizontalArrangement=Arrangement.spacedBy(10.dp)){
                Icon(Icons.Outlined.AccountCircle,null,Modifier.size(48.dp),tint=Jade)
                Column(Modifier.weight(1f)){
                    Text("我的口味",Modifier.semantics{heading()},style=MaterialTheme.typography.headlineSmall)
                    Text(info.s("user")+" · "+(if(maintainer)"维护者 · "+scope.joinToString("、") else b.f.campus),
                        color=Muted,style=MaterialTheme.typography.bodySmall)
                }
                Secondary("编辑",enabled=ready){b.go(Route.Profile)}
            }
            Spacer(Modifier.height(10.dp))
            FlowRow(horizontalArrangement=Arrangement.spacedBy(6.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
                for(label in listOf(
                    if(profile.limitCents()!=null)"¥"+profile.amountText()+" 以内" else "未设常用预算",
                    profile.strings("likes").joinToString("、").ifEmpty{"未设喜好"},
                    (profile.strings("avoids")+listOfNotNull(if(profile.optBoolean("strictNoSpice"))"辣" else null))
                        .distinct().joinToString("、").let{if(it.isEmpty())"未设忌口" else "避开 "+it}
                ))Text(label,Modifier.background(Mint,RoundedCornerShape(8.dp)).padding(6.dp),
                    color=Spice,style=MaterialTheme.typography.labelMedium)
            }
        }
        Text("上次反馈的影响",Modifier.semantics{heading()},style=MaterialTheme.typography.titleLarge)
        PlanCard{
            Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){
                AiSpark(Modifier.size(18.dp))
                Text(if(last==null)"这顿吃得怎么样？" else listOf(last.s("name"),last.s("note"),last.s("rating"))
                    .filter{it.isNotBlank()}.joinToString(" · "),style=MaterialTheme.typography.titleMedium)
            }
            Text(if(last==null)"吃过后记下感受，再决定是否调整推荐。" else lastEffect(last,b.rank),
                Modifier.padding(vertical=10.dp),style=MaterialTheme.typography.bodyMedium,color=Muted)
            if(last==null)Secondary("查看用餐记录",Modifier.fillMaxWidth(),ready){b.go(Route.Records)}
            else {
                Secondary("编辑并试算",Modifier.fillMaxWidth(),ready){b.open(Target(Route.Records,id=last.id()))}
                AccountLine("查看来源与撤回",Icons.Outlined.History,enabled=ready){b.go(Route.Feedback)}
            }
        }
        PlanCard(padding=10.dp){
        AccountLine("我的清单",Icons.AutoMirrored.Outlined.List,"查看收藏、管理分享"){b.go(Route.Lists)}
        HorizontalDivider(color=DividerA)
        AccountLine("一起吃",Icons.Outlined.Group){b.go(Route.Room)}
        HorizontalDivider(color=DividerA)
        AccountLine("饮食计划",Icons.Outlined.DateRange){b.go(Route.Plans)}
        HorizontalDivider(color=DividerA)
        AccountLine("就餐记录",Icons.Outlined.CalendarToday){b.go(Route.Records)}
        AccountLine("口味档案",Icons.Outlined.Tune,buildList{
            if(profile.limitCents()!=null)add("常用 "+profile.amountText()+" 元")
            addAll(profile.strings("likes"))
            if(profile.strings("avoids").isNotEmpty())add("避开 "+profile.strings("avoids").joinToString("、"))
        }.joinToString(" · ").ifEmpty{"常用预算、喜好与忌口"}){b.go(Route.Profile)}
        AccountLine("收藏与避雷",Icons.Outlined.BookmarkBorder,
            "收藏 "+info.strings("favorites").size+" · 避雷 "+info.strings("blocked").size){b.go(Route.Marks)}
        AccountLine("食堂热度",Icons.Outlined.Whatshot){b.go(Route.Heat)}
        AccountLine("推荐历史",Icons.Outlined.History){b.go(Route.History)}
        if(info.s("role")=="student")AccountLine("我的评价",Icons.Outlined.RateReview,b.f.campus){b.go(Route.MyReviews)}
        AccountLine("反馈来源",Icons.Outlined.Forum){b.go(Route.Feedback)}
        HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
        AccountLine("纠错进度",Icons.AutoMirrored.Outlined.FactCheck){b.go(Route.Changes)}
        if(info.s("role")=="student")AccountLine("维护小组",Icons.Outlined.Groups){b.go(Route.Groups)}
        if(maintainer && b.f.campus in scope)AccountLine("审核",Icons.AutoMirrored.Outlined.Rule,b.f.campus){b.go(Route.Review)}
        if(maintainer && b.f.campus in scope)AccountLine("评价审核",Icons.Outlined.RateReview,b.f.campus){b.go(Route.RatingQueue)}
        AccountLine("刷新",Icons.Outlined.Refresh,enabled=ready){b.refresh()}
        if(b.undoId.isNotEmpty())AccountLine("撤销修改",Icons.AutoMirrored.Outlined.Undo,enabled=ready){b.undo()}
        }
        PhotoContribution(b)
        Secondary("退出登录",Modifier.fillMaxWidth()){b.logout()}
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun CollectionPage(b:Bites){
    val history=b.route==Route.History
    val index=remember(b.menu){b.menu.associateBy{it.id()}}
    var confirm by remember{mutableStateOf(false)}
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal=20.dp),
        verticalArrangement=Arrangement.spacedBy(12.dp)){
        Text(b.route.title,style=MaterialTheme.typography.headlineMedium,color=Ink)
        if(history){
            val list=b.me.rows("history").sortedByDescending{it.optLong("at")}
            if(list.isEmpty())Text("选定一道菜后，可以在这里回看。",color=Muted)
            else if(!confirm)Secondary("清空历史"){confirm=true}
            else {
                Text("确认清空本人的推荐历史？就餐记录会保留。")
                Primary("确认清空",enabled=!b.busy){
                    b.save("history",obj("delete" to true),"已清空历史",Route.History)
                    confirm=false
                }
                Secondary("取消"){confirm=false}
            }
            list.forEach{h->
                if(h.s("exploration").isNotBlank())
                    Text("尝鲜选定 · "+h.s("exploration"),style=MaterialTheme.typography.labelSmall,color=Jade)
                Text(h.s("day")+" · "+h.s("period"),color=Muted,style=MaterialTheme.typography.bodySmall)
                for(id in h.strings("ids")){
                    val row=index[id]
                    if(row!=null) AccountLine(row.s("name"),if(h.s("chosen")==id)"当时选定" else "当时备选",
                        { RecallThumbnail(row,id) }){b.go(Route.Detail,row)}
                    else Text("其他校区或已下架",color=Muted)
                }
                HorizontalDivider()
            }
        }else for(kind in listOf("favorites","blocked")){
            val favorite=kind=="favorites"
            val names=b.me.strings(kind)
            Text((if(favorite)"收藏" else "避雷")+" · "+names.size,color=Jade,style=MaterialTheme.typography.titleMedium)
            if(names.isEmpty())Text(if(favorite)"在菜品旁点收藏，方便下次查找。" else "加入避雷的菜不会再被推荐。",color=Muted)
            for(id in names){
                val x=index[id]
                if(x!=null){
                    AccountLine(x.s("name"),x.location(),{ RecallThumbnail(x,id) }){b.go(Route.Detail,x)}
                    Secondary(if(favorite)"取消收藏" else "解除避雷"){b.go(if(favorite)Route.Favorite else Route.Block,x)}
                }else{
                    Text("其他校区或已下架 · "+id.takeLast(6),color=Muted)
                    var verify by remember(id,kind){mutableStateOf(false)}
                    Secondary(if(verify)"确认移除" else "移除此标记",enabled=!b.busy){
                        if(!verify)verify=true else b.save("marks",obj("offer" to id,"kind" to if(favorite)"favorite" else "blocked",
                            "enabled" to false),"已移除标记",Route.Marks)
                    }
                }
            }
        }
        Spacer(Modifier.height(22.dp))
    }
}

@Composable
private fun ConfirmMark(b:Bites){
    val item=b.target.item?:return
    val favorite=b.route==Route.Favorite
    val enable=item.id() !in b.me.strings(if(favorite)"favorites" else "blocked")
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(20.dp),verticalArrangement=Arrangement.spacedBy(14.dp)){
        Text(if(enable)"核对菜品" else "移除标记",color=Ink,style=MaterialTheme.typography.headlineMedium)
        if(!item.isNull("media"))CloudPhoto(item.optJSONObject("media"),Modifier.fillMaxWidth().height(156.dp))
        Text(item.s("name"),style=MaterialTheme.typography.titleLarge,color=Ink)
        Text(item.location(),color=Muted)
        Text(listOf(item.money(),item.s("spec"),item.s("status")).filter(String::isNotBlank).joinToString(" · "),color=Jade)
        Text(if(favorite)"收藏只改变个人列表与推荐排序，不会增加就餐次数。" else
            if(enable)"以后推荐时会跳过这道菜。可在“我的”里解除。" else "解除后，仍会按本人的预算与忌口筛选。",color=Muted)
        val pending=b.uncertain!=null
        Primary("确认"+(if(enable)"" else "取消")+b.route.title,Modifier.fillMaxWidth(),!b.busy && !pending){
            b.mark(item,favorite,enable)
        }
        Secondary(if(pending)"返回" else "取消",Modifier.fillMaxWidth(),!b.busy){b.back()}
    }
}
