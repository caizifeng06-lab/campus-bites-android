@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowRight
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

/** Query state lives in one Bites session. Responses live only on the active page. */
internal data class DirectoryFilter(
    val q:String="", val nearby:Boolean=false, val delivery:Boolean=false,
    val onlyActive:Boolean=false, val onlyImages:Boolean=false, val category:String="",
    val price:Int?=null, val sort:String="", val placeName:String="",
    val placeId:String="", val stall:String="", val maxFen:Int?=null
){
    val ceiling get()=maxFen ?: price?.times(100)
    val shop get()=placeId.isNotEmpty()
    val kind get()=if(nearby)"周边" else "校内"
    val narrowed get()=this!=DirectoryFilter(nearby=nearby,placeId=placeId)
    fun request(f:MealScope,cfg:J,cursor:String)=f.copy(action="rank",previous="").request().apply{
        pins.forEach{put(it,cfg.get(it))}
        put("kind",kind)
        put("limit",20)
        put("q",q.trim())
        put("delivery",delivery)
        put("onlyActive",onlyActive)
        put("onlyImages",onlyImages)
        put("category",category)
        put("sort",sort)
        ceiling?.let{put("maxPriceCents",it)}
        if(placeName.isNotEmpty())put("placeName",placeName)
        if(shop)put("placeId",placeId)
        if(stall.isNotEmpty())put("stall",stall)
        if(cursor.isNotEmpty())put("cursor",cursor)
    }
}

class DiscoveryState {
    internal var filter by mutableStateOf(DirectoryFilter())
    internal var shop by mutableStateOf(DirectoryFilter())
    var term:String
        get()=filter.q
        set(value){filter=filter.copy(q=value)}
    var photos by mutableStateOf(true)
    var list by mutableStateOf(LazyListState())
    var inner by mutableStateOf(LazyListState())
    var pages=1
    var innerPages=1
    var left by mutableStateOf("")
    var leftName by mutableStateOf("")

    fun first(x:J?){
        left=x?.id().orEmpty()
        leftName=x?.s("name").orEmpty()
    }
    fun enter(placeId:String, keepFilters:Boolean=false){
        inner=LazyListState()
        innerPages=1
        shop=if(keepFilters)filter.copy(placeId=placeId,placeName="") else DirectoryFilter(nearby=filter.nearby,placeId=placeId)
    }
    fun leave(){shop=DirectoryFilter()}
    internal fun edit(next:DirectoryFilter){
        if(next.shop){
            inner=LazyListState()
            innerPages=1
            shop=next
        }else{
            leave()
            list=LazyListState()
            pages=1
            filter=next
        }
    }
}

internal data class DirectoryPage(
    val rows:List<J> = emptyList(),val store:J?=null,val total:Int=0,
    val version:String="", val cursor:String=""
){
    fun append(response:J,f:MealScope,filter:DirectoryFilter):DirectoryPage{
        val next=response.s("nextCursor")
        val token=response.s("version")
        val count=response.getInt("total")
        require(response.s("campus")==f.campus && response.s("day")==f.day && response.s("period")==f.period)
        require(token.isNotEmpty() && count in 0..50000)
        require(version.isEmpty() || (version==token && count==total && cursor.isNotEmpty()))
        val batch=response.rows()
        val result=rows+batch
        require(batch.size<=20 && (batch.isNotEmpty() || count==0) && result.size<=count)
        require((result.size==count)==next.isEmpty() && (next.isEmpty() || next!=cursor))

        fun validateOffer(x:J,place:String){
            require(x.s("placeId")==place && x.s("kind")==filter.kind)
            checkOffer(x,f,false)
        }
        fun validateStore(card:J){
            val id=card.s("placeId")
            require(validId(id) && card.s("place").isNotBlank() && card.s("campus")==f.campus && card.s("kind")==filter.kind)
            require(card.i("matched") in 0..card.i("available") && card.i("available")<=card.i("total"))
            require(card.rows("hits").size<=2)
            card.rows("hits").forEach{validateOffer(it,id)}
        }
        val shop=if(filter.shop)response.getJSONObject("store") else null
        if(shop!=null){
            validateStore(shop)
            require(shop.s("placeId")==filter.placeId)
            batch.forEach{validateOffer(it,filter.placeId)}
            require(result.distinctBy{it.id()}.size==result.size)
        }else{
            batch.forEach(::validateStore)
            require(result.distinctBy{it.s("placeId")}.size==result.size)
        }
        return DirectoryPage(result,shop,count,token,next)
    }
}

@Composable
internal fun DirectoryList(b:Bites, load:suspend (J)->J = b::directory){
    val d=b.discovery
    BackHandler(enabled=d.shop.shop){d.leave()}
    BoxWithConstraints(Modifier.fillMaxSize()){
        val split=(LocalNavigationRail.current || maxWidth>=600.dp) && d.shop.shop
        val compact=split && maxWidth.value/LocalDensity.current.fontScale<680
        Row(Modifier.fillMaxSize()){
            if(!d.shop.shop || split){
                Box(Modifier.weight(1f)){DirectoryPanel(b,d.filter,compact,load)}
            }
            if(split)VerticalDivider()
            if(d.shop.shop) Box(Modifier.weight(if(split)1.18f else 1f)){
                key(d.shop.placeId){DirectoryPanel(b,d.shop,compact,load)}
            }
        }
    }
}

@Composable
private fun DirectoryPanel(b:Bites,filter:DirectoryFilter,compact:Boolean,load:suspend (J)->J){
    val d=b.discovery
    val inside=filter.shop
    val focus=LocalFocusManager.current
    val cfg=b.cfg
    val scope=b.f
    var section by remember{mutableStateOf("")}
    fun expand(name:String){focus.clearFocus();section=if(section==name)"" else name}
    BackHandler(enabled=section.isNotEmpty()){section=""}
    var retry by remember{mutableIntStateOf(0)}
    var page by remember(filter,cfg,scope,b.me,retry){mutableStateOf<DirectoryPage?>(null)}
    var loading by remember(filter,cfg,scope,b.me,retry){mutableStateOf(true)}
    var failure by remember(filter,cfg,scope,b.me,retry){mutableStateOf("")}
    var wanted by remember(filter){mutableIntStateOf(if(inside)d.innerPages else d.pages)}
    var loaded by remember(filter,cfg,scope,b.me,retry){mutableIntStateOf(0)}
    LaunchedEffect(filter,cfg,scope,b.me,retry,wanted){
        loading=true
        try{
            if(filter.q.isNotEmpty() && page==null)delay(220)
            var result=page?:DirectoryPage()
            var n=loaded
            while(n<wanted && (n==0 || result.cursor.isNotEmpty())){
                val reply=load(filter.request(scope,cfg,result.cursor))
                result=result.append(reply,scope,filter)
                n++
            }
            page=result
            loaded=n
            if(inside)d.innerPages=n else d.pages=n
        }catch(e:CancellationException){throw e}
        catch(e:Exception){
            page=null
            failure=when((e as? CloudError)?.status){
                409->"菜单已变更，请刷新核对"
                404->"这家店已下架，请返回发现"
                0->"连接中断，请检查网络后重试"
                else->"暂时无法获取门店，请重试"
            }
        }finally{loading=false}
    }
    val result=page
    val title=if(inside)result?.store?.s("place")?.placeText()?:"店内菜单" else "发现"
    var longTitle by remember(title){mutableStateOf(false)}
    Column(Modifier.fillMaxSize().padding(horizontal=16.dp)){
        val headingStyle=if(compact)MaterialTheme.typography.titleMedium else MaterialTheme.typography.headlineMedium
        val header=Modifier.fillMaxWidth().heightIn(min=48.dp)
        if(inside){
            Row(header,verticalAlignment=Alignment.CenterVertically){
                IconButton({d.leave()},Modifier.size(48.dp)){Icon(Icons.AutoMirrored.Outlined.ArrowBack,"返回发现")}
                Text(title,Modifier.weight(1f).semantics{heading()},style=headingStyle,
                    maxLines=2,overflow=TextOverflow.Ellipsis,onTextLayout={longTitle=it.hasVisualOverflow})
            }
        }else{
            // Measure both at their natural width. Wrap the campus picker, never the two-character heading.
            FlowRow(header,horizontalArrangement=Arrangement.SpaceBetween,verticalArrangement=Arrangement.Center){
                Text(title,Modifier.align(Alignment.CenterVertically).padding(end=8.dp)
                    .width(IntrinsicSize.Max).semantics{heading()},style=headingStyle)
                TextButton({expand("校区")},Modifier.align(Alignment.CenterVertically).heightIn(min=48.dp),enabled=!b.busy){
                    Text(scope.campus+"校区",Modifier.weight(1f,fill=false),color=Muted)
                    Icon(Icons.Outlined.ExpandMore,null,Modifier.size(18.dp))
                }
            }
        }
        val holder=if(inside)"搜这家店的菜或窗口" else "搜食堂、窗口、商家或菜名"
        val hint=if(!compact)holder else if(inside)"搜店内" else "搜门店"
        val background=MaterialTheme.colorScheme.surfaceVariant
        TextField(value=filter.q,onValueChange={
            section=""
            d.edit(filter.copy(q=it.take(80)))
        },singleLine=true,modifier=Modifier.fillMaxWidth().semantics{contentDescription=holder},shape=RoundedCornerShape(14.dp),
            textStyle=MaterialTheme.typography.bodyMedium,
            colors=TextFieldDefaults.colors(focusedContainerColor=background,unfocusedContainerColor=background,
                focusedIndicatorColor=Color.Transparent,unfocusedIndicatorColor=Color.Transparent),
            leadingIcon={Icon(Icons.Outlined.Search,null,Modifier.size(20.dp))},
            placeholder={Text(hint,maxLines=1,style=MaterialTheme.typography.bodyMedium)},
            trailingIcon=if(filter.q.isEmpty())null else ({
                IconButton({d.edit(filter.copy(q=""))},Modifier.size(48.dp)){Icon(Icons.Outlined.Close,"清空搜索")}
            }),keyboardOptions=KeyboardOptions(imeAction=ImeAction.Search),
            keyboardActions=KeyboardActions(onSearch={focus.clearFocus()}))
        if(failure.isNotEmpty()){
            Column(Modifier.verticalScroll(rememberScrollState()).padding(vertical=16.dp)){
                Text(failure,style=MaterialTheme.typography.bodyMedium)
                Secondary("重试",enabled=!b.busy){
                    if(failure.contains("刷新"))b.refresh() else retry++
                }
            }
        }else if(result==null){
            LinearProgressIndicator(Modifier.fillMaxWidth().padding(vertical=12.dp))
        }else{
            LazyColumn(state=if(inside)d.inner else d.list,modifier=Modifier.fillMaxSize(),
                contentPadding=PaddingValues(bottom=18.dp)){
                item("controls"){
                    result.store?.let{
                        if(longTitle)Text(title,style=MaterialTheme.typography.titleMedium)
                        StoreSummary(it)
                        PlaceReviewLink(b,it.s("placeId"))
                    }
                    DirectoryControls(b,filter,section,::expand,result.store)
                    if(result.rows.isEmpty())
                        Text("没有符合条件的菜品",Modifier.padding(vertical=18.dp),color=Ink)
                }
                if(result.rows.isNotEmpty()){
                    if(inside){
                        val groups=result.rows.groupBy{it.s("windowId") to it.s("stall")}
                        for((id,group) in groups){
                            item("window-$id"){
                                Text(if(id.first.isBlank())id.second.ifBlank{"窗口"}+" · 待核实" else id.second,
                                    Modifier.padding(top=16.dp,bottom=5.dp).semantics{heading()},
                                    style=MaterialTheme.typography.titleMedium)
                            }
                            items(group,key={it.id()}){x->DirectoryDish(b,x,compact)}
                        }
                    }else{
                        items(result.rows,key={it.s("placeId")}){place->StoreCard(b,place,filter,compact)}
                    }
                    if(result.cursor.isNotEmpty())item("next"){
                        Secondary(if(loading)"正在加载…" else "加载更多 · "+result.rows.size+"/"+result.total,
                            Modifier.fillMaxWidth(),!loading){wanted=loaded+1}
                    }
                }
            }
        }
    }
}


@Composable
private fun Chip(label:String,active:Boolean=false,action:()->Unit){
    Box(Modifier.sizeIn(minWidth=48.dp,minHeight=48.dp).semantics{selected=active}
        .clickable(onClick=action),contentAlignment=Alignment.Center){
        Text(label,Modifier.background(if(active)Mint else MaterialTheme.colorScheme.surfaceVariant,
            RoundedCornerShape(11.dp)).padding(horizontal=11.dp,vertical=7.dp),
            color=if(active)Jade else Muted,style=MaterialTheme.typography.titleSmall)
    }
}

@Composable
private fun DirectoryControls(b:Bites,f:DirectoryFilter,section:String,expand:(String)->Unit,shop:J?){
    val d=b.discovery
    fun apply(next:DirectoryFilter){
        expand("")
        d.edit(next)
    }
    fun kind(nearby:Boolean){if(nearby!=f.nearby)apply(DirectoryFilter(nearby=nearby))}
    val choices=Arrangement.spacedBy(6.dp)
    if(section=="校区")FlowRow(horizontalArrangement=choices){
        b.cfg.strings("campuses").filter{it!=b.f.campus}.forEach{campus->
            Chip(campus+"校区"){
                expand("")
                b.change(b.f.copy(campus=campus,place=null,seen=emptySet(),skipped=emptyList(),
                    action="rank",previous=""))
            }
        }
    }
    FlowRow(modifier=Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
        if(shop==null){
            for(nearby in listOf(false,true)){
                val active=f.nearby==nearby
                Column(Modifier.heightIn(min=48.dp).semantics{selected=active}.clickable{kind(nearby)},
                    verticalArrangement=Arrangement.Center){
                    Text(if(nearby)"周边商家" else "校内食堂",color=if(active)Ink else Muted,
                        style=if(active)MaterialTheme.typography.titleMedium else MaterialTheme.typography.bodyMedium)
                    if(active)Box(Modifier.padding(top=5.dp).width(56.dp).height(3.dp)
                        .background(Jade,RoundedCornerShape(2.dp)))
                }
            }
        }else{
            Chip("全部",f.stall.isEmpty()){apply(f.copy(stall=""))}
            val windows=shop.rows("windows").filter{it.s("windowId").isNotEmpty()}
            windows.take(2).forEach{w->
                val label=w.s("stall")
                Chip(label,f.stall==label){apply(f.copy(stall=label))}
            }
            if(windows.size>2)Chip("更多窗口",windows.drop(2).any{it.s("stall")==f.stall}){expand("窗口")}
        }
        TextButton({expand("筛选")},Modifier.heightIn(min=48.dp)){Text("筛选",color=if(f.narrowed)Jade else Muted)}
    }
    if(section=="窗口")FlowRow(horizontalArrangement=choices){
        shop?.rows("windows")?.filter{it.s("windowId").isNotEmpty()}?.drop(2)?.forEach{
            Chip(it.s("stall"),f.stall==it.s("stall")){apply(f.copy(stall=it.s("stall")))}
        }
    }
    if(section in listOf("筛选","价格","排序","地点")){
        FlowRow(horizontalArrangement=choices){
            Chip(f.ceiling?.let{yuan(it)+"元内"}?:"价格",f.ceiling!=null){expand("价格")}
            Chip(f.sort.ifBlank{"综合"},f.sort.isNotEmpty()){expand("排序")}
            if(!f.shop)Chip(f.placeName.placeText().ifBlank{"地点"},f.placeName.isNotEmpty()){expand("地点")}
            Chip(if(d.photos)"列表" else "图文"){d.photos=!d.photos}
        }
        when(section){
            "价格" -> FlowRow(horizontalArrangement=choices){
                Chip("不限",f.ceiling==null){apply(f.copy(price=null,maxFen=null))}
                b.cfg.strings("budgets").mapNotNull{it.toIntOrNull()}.forEach{v->
                    Chip(v.toString()+"元内",f.ceiling==v*100){apply(f.copy(price=v,maxFen=null))}
                }
                var budget by remember(f.ceiling){mutableStateOf(f.ceiling?.let(::yuan).orEmpty())}
                OutlinedTextField(budget,{budget=it},label={Text("价格上限（元）")},singleLine=true,
                    keyboardOptions=KeyboardOptions(keyboardType=androidx.compose.ui.text.input.KeyboardType.Decimal),
                    isError=budget.isNotBlank() && parseFen(budget)==null)
                TextButton({apply(f.copy(price=null,maxFen=parseFen(budget)))},enabled=parseFen(budget)!=null){Text("按金额筛选")}
            }
            "排序" -> FlowRow(horizontalArrangement=choices){
                b.cfg.strings("sorts").forEach{Chip(it,f.sort==it){apply(f.copy(sort=it))}}
            }
            "地点" -> Column(Modifier.heightIn(max=190.dp).verticalScroll(rememberScrollState())){
                b.menu.filter{it.s("kind")==f.kind}.map{it.s("place")}.distinct().forEach{place->
                    Chip(place.placeText(),f.placeName==place){apply(f.copy(placeName=if(f.placeName==place)"" else place))}
                }
            }
            else -> FlowRow(horizontalArrangement=choices){
                if(!f.nearby)Chip("本餐供应",f.onlyActive){apply(f.copy(onlyActive=!f.onlyActive))}
                Chip("只看有图",f.onlyImages){apply(f.copy(onlyImages=!f.onlyImages))}
                b.cfg.strings("categories").forEach{label->
                    Chip(label,f.category==label){apply(f.copy(category=if(f.category==label)"" else label))}
                }
            }
        }
        TextButton({expand("")}){Text("收起筛选")}
    }
    if(f.narrowed || f.nearby || !d.photos)FlowRow(horizontalArrangement=choices){
        if(f.nearby)Chip("外卖线索",f.delivery){apply(f.copy(delivery=!f.delivery))}
        if(f.onlyImages)Chip("只看有图",true){apply(f.copy(onlyImages=false))}
        if(f.onlyActive)Chip("本餐供应",true){apply(f.copy(onlyActive=false))}
        f.ceiling?.let{Chip(yuan(it)+"元内",true){apply(f.copy(price=null,maxFen=null))}}
        if(f.category.isNotEmpty())Chip(f.category,true){apply(f.copy(category=""))}
        if(f.placeName.isNotEmpty())Chip(f.placeName.placeText(),true){apply(f.copy(placeName=""))}
        if(f.sort.isNotEmpty())Chip(f.sort,true){apply(f.copy(sort=""))}
        if(!d.photos && section.isBlank())Chip("图文"){d.photos=true}
        if(f.narrowed)TextButton({apply(DirectoryFilter(nearby=f.nearby,placeId=f.placeId))}){Text("清空条件")}
    }
    if(f.delivery){
        val n=b.menu.filter{it.s("delivery").isNotBlank()}.distinctBy{it.s("placeId")}.size
        Caption("全校 "+b.cfg.i("deliveryPlaces")+" 处 · 本校区 "+n+" 处")
        Caption("旧资料仅提供线索，配送范围请向商家核实。")
    }
    if(d.left.isNotEmpty()){
        Row(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(12.dp)).padding(horizontal=12.dp),
            verticalAlignment=Alignment.CenterVertically){
            Text("待对比 · "+d.leftName,Modifier.weight(1f),color=Jade)
            TextButton({d.first(null)}){Text("取消对比")}
        }
    }
}

private fun priceRange(place:J):String{
    if(place.isNull("minPriceCents") || place.isNull("maxPriceCents"))return ""
    val low=obj("priceCents" to place.i("minPriceCents")).money()
    val high=obj("priceCents" to place.i("maxPriceCents")).money()
    return if(high==low)low else "$low – $high"
}

@Composable
private fun StoreSummary(place:J){
    val total=place.i("total")
    val available=place.i("available")
    val matched=place.i("matched")
    val label=if(available>0)"本餐已核实 $available 道 · 符合条件 $matched 道" else "参考菜单 · 共 $total 道"
    FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
        Text(label,color=Muted,style=MaterialTheme.typography.bodySmall)
        priceRange(place).takeIf{it.isNotBlank()}?.let{Text(it,color=Ink,style=MaterialTheme.typography.titleSmall)}
    }
    val summary=place.optJSONObject("ratingSummary")
    val campus=place.s("campus")+if(place.s("kind")=="周边")"周边" else ""
    val location=place.s("locationHint").ifBlank{if(place.s("kind")=="周边")"地址待核实" else "校内"}
    FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp)){
        Caption("$campus · $location")
        if(summary!=null){
            Caption(if(summary.opt("count")==0)"店铺 0 人评价" else "店铺")
            RatingLabel(summary)
        }else Caption("店铺评分暂不可用")
    }
    val details=buildList{
        fun count(label:String,n:Int){if(n>0)add("$label $n 道")}
        fun split(totalKey:String,aKey:String,aLabel:String,bKey:String,bLabel:String,fallback:String){
            val n=place.i(totalKey)
            val a=place.opt(aKey) as? Int
            val b=place.opt(bKey) as? Int
            // Older directories return only the totals. Do not infer the specific reason.
            if(a==null || b==null || a !in 0..n || b!=n-a)count(fallback,n)
            else{
                count(aLabel,a)
                count(bLabel,b)
            }
        }
        if(available>0 && total!=available)count("共",total)
        count("待核实",place.i("pending"))
        count("已过期",place.i("expired"))
        count("核实冲突",place.i("conflict"))
        split("closed","closedOffers","窗口停业","pausedWindowOffers","窗口暂停","窗口暂停或停业")
        split("unavailable","soldOut","售罄","pausedOffers","暂停供应","暂不可选")
    }
    if(details.isNotEmpty())Text(details.joinToString(" · "),color=Muted,style=MaterialTheme.typography.labelSmall)
}

@Composable
private fun StoreCard(b:Bites,place:J,filter:DirectoryFilter,compact:Boolean){
    val d=b.discovery
    val id=place.s("placeId")
    val searching=filter.q.isNotBlank() || filter.narrowed
    val covers=place.rows("covers").mapNotNull{photo->
        val offer=b.menu.firstOrNull{it.id()==photo.s("offerId") && it.s("placeId")==id}
        offer?.authorizedPhoto(photoTime(offer.optJSONObject("media")))?.takeIf{it.s("url")==photo.s("url")}
    }.distinctBy{it.s("sha256")}.take(2)
    val focus=LocalFocusManager.current
    Column(Modifier.fillMaxWidth().padding(vertical=9.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
        Column(Modifier.fillMaxWidth().clickable(enabled=!b.busy,onClickLabel="进店"){
            focus.clearFocus()
            d.enter(id)
        }){
            Row(Modifier.fillMaxWidth().heightIn(min=48.dp),verticalAlignment=Alignment.CenterVertically){
                if(covers.isEmpty() && !searching && !compact){
                    Icon(Icons.Outlined.Restaurant,null,Modifier.padding(end=8.dp).size(21.dp),tint=Muted)
                }
                Text(place.s("place").placeText(),Modifier.weight(1f).semantics{heading()},
                    style=if(compact)MaterialTheme.typography.titleMedium else MaterialTheme.typography.headlineSmall)
                Text("进店",color=Jade,style=MaterialTheme.typography.titleSmall)
                Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight,null,Modifier.size(20.dp),tint=Jade)
            }
            StoreSummary(place)
            if(d.photos && !searching && covers.isNotEmpty()){
                Row(Modifier.fillMaxWidth().padding(top=9.dp),horizontalArrangement=Arrangement.spacedBy(7.dp)){
                    covers.forEachIndexed{i,photo->
                        CloudPhoto(photo,Modifier.weight(if(i==0)1.45f else 1f).height(104.dp))
                    }
                }
            }
        }
        if(searching){
            val hits=place.rows("hits")
            hits.forEach{DirectoryDish(b,it,compact)}
            val more=place.i("hitCount")-hits.size
            if(more>0)TextButton({focus.clearFocus();d.enter(id,true)}){Text("再看 $more 道符合筛选的菜")}
        }
    }
    HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
}

@Composable
private fun DirectoryDish(b:Bites,x:J,compact:Boolean){
    val image=x.authorizedPhoto(photoTime(x.optJSONObject("media")))
    val focus=LocalFocusManager.current
    Row(Modifier.fillMaxWidth().heightIn(min=56.dp).clickable(enabled=!b.busy){
        focus.clearFocus()
        b.go(Route.Detail,x)
    }.padding(vertical=9.dp),verticalAlignment=Alignment.CenterVertically,
        horizontalArrangement=Arrangement.spacedBy(10.dp)){
        val stackPhoto=compact && LocalDensity.current.fontScale>1.2f && image!=null
        if(b.discovery.photos && !stackPhoto){
            if(image!=null)CloudPhoto(image,Modifier.size(76.dp))
            else Icon(Icons.Outlined.Restaurant,"暂无可用图片",Modifier.size(24.dp),tint=Muted)
        }
        Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)){
            if(b.discovery.photos && stackPhoto)CloudPhoto(image,Modifier.fillMaxWidth().height(104.dp))
            FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                Text(x.s("name"),style=MaterialTheme.typography.titleMedium)
                Text(x.money(),color=if(x.active(b))Ink else Muted,style=MaterialTheme.typography.titleSmall)
            }
            val detail=listOf(x.s("stall"),x.s("spec").ifBlank{"规格不详"},x.s("category"),
                x.strings("tags").take(2).joinToString(" · ")).filter{it.isNotBlank()}
            Caption(detail.joinToString(" · "))
            OfferRatings(x,includeStore=false)
            val source=if(x.active(b)){
                val at=stampTime(x.optLong("verifiedAt"),b.cfg)
                (if(x.optBoolean("matches"))"符合条件 · " else "")+x.s("supplySource")+" "+at
            }else (if(!x.isNull("priceCents"))"参考价 · " else "")+x.supplyNote()
            Text(source,style=MaterialTheme.typography.labelSmall,color=if(x.active(b))Jade else Muted)
        }
    }
}

@Composable
private fun Caption(label:String){
    Text(label,color=Muted,style=MaterialTheme.typography.bodySmall)
}
