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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.sp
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
            if(!card.isNull("matchedMinPriceCents")){
                val low=card.opt("matchedMinPriceCents")
                require(low is Int && low in 0..99999 && card.i("matched")>0 &&
                    !card.isNull("minPriceCents") && !card.isNull("maxPriceCents") &&
                    low in card.i("minPriceCents")..card.i("maxPriceCents"))
            }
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
    var searchInside by remember { mutableStateOf(filter.q.isNotEmpty()) }
    val state=if(inside)d.inner else d.list
    LaunchedEffect(section) {
        if(section.isNotEmpty() && (state.firstVisibleItemIndex>0 || state.firstVisibleItemScrollOffset>0))state.scrollToItem(0)
    }
    BoxWithConstraints(Modifier.fillMaxSize()){
        val separateKinds=compact || maxWidth.value/LocalDensity.current.fontScale<385
        Column(Modifier.fillMaxSize().padding(horizontal=if(compact)8.dp else 16.dp)){
            val header=Modifier.fillMaxWidth().heightIn(min=48.dp)
            val scale=LocalDensity.current.fontScale
            val keepSearch=compact || LocalNavigationRail.current || result==null || failure.isNotEmpty()
            if(inside){
                Row(header,verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
                    RoundAction(Icons.AutoMirrored.Outlined.ArrowBack,"返回发现"){d.leave()}
                    Text("店内菜单",Modifier.weight(1f).semantics{heading()},fontWeight=FontWeight.Bold,
                        fontSize=if(compact)16.sp else 20.sp,lineHeight=if(compact)22.sp else 28.sp)
                    val demo=result?.store?.isDemoDish()==true || result?.rows?.any{it.isDemoDish()}==true
                    if(!compact && scale<=1.3f && demo)DemoBadge()
                    if(!keepSearch)RoundAction(if(searchInside)Icons.Outlined.Close else Icons.Outlined.Search,
                        if(searchInside)"收起店内搜索" else "搜这家店的菜或窗口"){
                        if(searchInside && filter.q.isNotBlank())d.edit(filter.copy(q=""))
                        searchInside=!searchInside
                    }
                    if(!compact)RoundAction(Icons.Outlined.Tune,"店内筛选"){expand("筛选")}
                }
            }else{
                if(!compact)BrandBar(b){expand("校区")}
                FlowRow(header,horizontalArrangement=Arrangement.SpaceBetween,verticalArrangement=Arrangement.Center,
                    maxItemsInEachRow=if(compact && scale>1.3f)1 else 2){
                    Text(if(compact)"发现" else "发现餐厅",Modifier.align(Alignment.CenterVertically)
                        .padding(end=8.dp).width(IntrinsicSize.Max).semantics{heading()},fontWeight=FontWeight.Bold,
                        fontSize=if(compact)16.sp else 18.sp,lineHeight=if(compact)22.sp else 25.sp)
                    if(compact){
                        OutlinedButton({expand("校区")},Modifier.align(Alignment.CenterVertically).heightIn(min=48.dp),
                            enabled=!b.busy,contentPadding=PaddingValues(horizontal=14.dp)){
                            Text(scope.campus+"校区",Modifier.weight(1f,fill=false),color=Ink,style=MaterialTheme.typography.titleSmall)
                            Icon(Icons.Outlined.ExpandMore,null,Modifier.size(18.dp))
                        }
                    }else{
                        FlowRow(verticalArrangement=Arrangement.Center,horizontalArrangement=Arrangement.spacedBy(8.dp)){
                            if(!separateKinds)for(nearby in listOf(false,true)){
                                Chip(if(nearby)"周边商家" else "校内食堂",nearby==filter.nearby){
                                    expand("")
                                    if(nearby!=filter.nearby)d.edit(DirectoryFilter(nearby=nearby))
                                }
                            }
                            Chip("筛选",filter.narrowed,icon=true){expand("筛选")}
                        }
                    }
                }
            }
            if(!inside || searchInside || keepSearch){
                val holder=if(inside)"搜这家店的菜或窗口" else "搜食堂、窗口、商家或菜名"
                val hint=if(compact || scale>1.3f){if(inside)"搜店内" else "搜门店"}
                    else if(inside)holder else "搜店名、窗口或菜品"
                TextField(filter.q,{
                    section=""
                    d.edit(filter.copy(q=it.take(80)))
                },singleLine=true,modifier=Modifier.fillMaxWidth().semantics{contentDescription=holder}
                    .border(1.dp,MaterialTheme.colorScheme.outlineVariant,RoundedCornerShape(14.dp)),
                    shape=RoundedCornerShape(14.dp),textStyle=MaterialTheme.typography.bodyMedium,
                    colors=TextFieldDefaults.colors(focusedContainerColor=Color.White,unfocusedContainerColor=Color.White,
                        focusedIndicatorColor=Color.Transparent,unfocusedIndicatorColor=Color.Transparent),
                    leadingIcon={Icon(Icons.Outlined.Search,null,Modifier.size(20.dp),tint=Jade)},
                    placeholder={Text(hint,maxLines=1,style=MaterialTheme.typography.bodyMedium)},
                    trailingIcon=if(filter.q.isEmpty())null else ({
                        IconButton({d.edit(filter.copy(q=""))},Modifier.size(48.dp)){Icon(Icons.Outlined.Close,"清空搜索")}
                    }),keyboardOptions=KeyboardOptions(imeAction=ImeAction.Search),
                    keyboardActions=KeyboardActions(onSearch={focus.clearFocus()}))
            }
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
                LazyColumn(state=state,modifier=Modifier.fillMaxSize(),
                    contentPadding=PaddingValues(bottom=18.dp)){
                    item("controls"){
                        result.store?.let{shop->
                            PlanCard(Modifier.fillMaxWidth().padding(vertical=8.dp)){
                                Text(shop.s("place").placeText(),Modifier.semantics{heading()},
                                    fontWeight=FontWeight.Bold,fontSize=18.sp,lineHeight=25.sp)
                                shop.o("ratingSummary").s("branchCode").takeIf{it.isNotBlank()}?.let{Caption("分店编号 $it")}
                                if((compact || scale>1.3f) && (shop.isDemoDish() || result.rows.any{it.isDemoDish()}))DemoBadge()
                                Spacer(Modifier.height(8.dp))
                                ReviewPreview(b,shop.s("placeId"),place=true,summary=shop.optJSONObject("ratingSummary"))
                            }
                        }
                        DirectoryControls(b,filter,section,::expand,result.store,compact,separateKinds)
                        if(result.rows.isEmpty())
                            Text("没有符合条件的菜品",Modifier.padding(vertical=18.dp),color=Ink)
                    }
                    if(result.rows.isNotEmpty()){
                        if(inside){
                            val groups=result.rows.groupBy{it.s("windowId") to it.s("stall")}
                            for((id,group) in groups){
                                item("window-$id"){
                                    if(id.first.isBlank() || groups.size>1 && compact)Text(if(id.first.isBlank())id.second.ifBlank{"窗口"}+" · 待核实" else id.second,
                                        Modifier.padding(top=16.dp,bottom=5.dp).semantics{heading()},
                                        style=MaterialTheme.typography.titleMedium)
                                    else Spacer(Modifier.height(2.dp))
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
}


@Composable
private fun Chip(label:String,active:Boolean=false,icon:Boolean=false,action:()->Unit){
    Box(Modifier.sizeIn(minWidth=48.dp,minHeight=48.dp).semantics{selected=active}
        .clickable(role=Role.Button,onClick=action),contentAlignment=Alignment.Center){
        val pill=RoundedCornerShape(24.dp)
        Row(Modifier.background(if(active)Mint else Color.White,pill)
            .border(1.dp,if(active)Color(0xFFF5BFA9) else MaterialTheme.colorScheme.outlineVariant,pill)
            .padding(horizontal=10.dp,vertical=7.dp),verticalAlignment=Alignment.CenterVertically,
            horizontalArrangement=Arrangement.spacedBy(4.dp)){
            if(icon || active)Icon(if(icon)Icons.Outlined.Tune else Icons.Outlined.Check,
                null,Modifier.size(16.dp),tint=if(active)Jade else Ink)
            Text(label,color=if(active)Jade else Ink,style=MaterialTheme.typography.bodySmall,fontWeight=FontWeight.SemiBold)
        }
    }
}

@Composable
private fun DirectoryControls(b:Bites,f:DirectoryFilter,section:String,expand:(String)->Unit,shop:J?,compact:Boolean,separateKinds:Boolean){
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
    if(shop!=null || separateKinds)FlowRow(modifier=Modifier.fillMaxWidth(),horizontalArrangement=choices){
        if(shop==null){
            for(nearby in listOf(false,true)){
                val active=f.nearby==nearby
                Chip(if(nearby)"周边商家" else "校内食堂",active){kind(nearby)}
            }
        }else{
            Chip("全部",f.stall.isEmpty()){apply(f.copy(stall=""))}
            val windows=shop.rows("windows").filter{it.s("windowId").isNotEmpty()}
            windows.take(3).forEach{w->
                val label=w.s("stall")
                Chip(label,f.stall==label){apply(f.copy(stall=label))}
            }
            if(windows.size>3)Chip("更多窗口",windows.drop(3).any{it.s("stall")==f.stall}){expand("窗口")}
        }
        if(compact)Chip("筛选",f.narrowed,icon=true){expand("筛选")}
    }
    if(section=="窗口")FlowRow(horizontalArrangement=choices){
        shop?.rows("windows")?.filter{it.s("windowId").isNotEmpty()}?.drop(3)?.forEach{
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
                Secondary("按金额筛选",enabled=parseFen(budget)!=null){apply(f.copy(price=null,maxFen=parseFen(budget)))}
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
        ChoiceGroup {
            Chip("收起筛选"){expand("")}
            Secondary("刷新",enabled=!b.busy){expand("");b.refresh()}
            if(b.undoId.isNotBlank())Secondary("撤销修改",enabled=!b.busy && b.uncertain==null){b.undo()}
            if(!b.member)Secondary("退出",enabled=!b.busy){b.logout()}
        }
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
        if(f.narrowed)Chip("清空条件"){apply(DirectoryFilter(nearby=f.nearby,placeId=f.placeId))}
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
            Secondary("取消对比"){d.first(null)}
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
private fun StoreSummary(b:Bites,place:J,searching:Boolean){
    val scope=if(searching)"全店 " else ""
    val total=place.i("total")
    val available=place.i("available")
    val matched=place.i("matched")
    val campus=place.s("campus")+if(place.s("kind")=="周边")"周边" else ""
    val location=place.s("locationHint").ifBlank{if(place.s("kind")=="周边")"地址待核实" else "校内"}
    val hasPrice=!place.isNull("matchedMinPriceCents")
    FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
        RatingEntry(b,place.optJSONObject("ratingSummary"),place.s("placeId"),place=true,compact=true)
        if(hasPrice)Text("$scope$matched 道符合 · ¥"+yuan(place.i("matchedMinPriceCents"))+" 起",
            Modifier.align(Alignment.CenterVertically),color=Ink,style=MaterialTheme.typography.titleSmall)
        else if(available==0)Text("${scope}参考菜单 · 共 $total 道",Modifier.align(Alignment.CenterVertically),
            color=Muted,style=MaterialTheme.typography.bodySmall)
    }
    if(!hasPrice && available>0)FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
        val label=if(place.i("courseAvailable")>0)"本餐可选" else "本餐已核实"
        Caption("$scope$label $available 道 · 符合条件 $matched 道")
        priceRange(place).takeIf{it.isNotBlank()}?.let{Text(it,color=Ink,style=MaterialTheme.typography.titleSmall)}
    }
    Caption("$campus · $location")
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
    val covers=(place.rows("covers")+listOfNotNull(place.optJSONObject("thirdCover"))).mapNotNull{photo->
        val offer=b.menu.firstOrNull{it.id()==photo.s("offerId") && it.s("placeId")==id}
        offer?.authorizedPhoto(photoTime(offer.optJSONObject("media")))?.takeIf{it.s("url")==photo.s("url")}
    }.distinctBy{it.s("sha256")}.take(3)
    val focus=LocalFocusManager.current
    PlanCard(Modifier.fillMaxWidth().padding(top=10.dp).clip(RoundedCornerShape(20.dp)),padding=0.dp){
        Column(Modifier.fillMaxWidth().clickable(enabled=!b.busy,onClickLabel="进店",role=Role.Button){
            focus.clearFocus()
            d.enter(id)
        }){
            if(d.photos && !searching && covers.isNotEmpty()){
                Row(Modifier.fillMaxWidth().height(if(compact)112.dp else 160.dp),
                    horizontalArrangement=Arrangement.spacedBy(4.dp)){
                    CloudPhoto(covers.first(),Modifier.weight(1.65f).fillMaxHeight())
                    if(covers.size>1)Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(4.dp)){
                        covers.drop(1).forEach{CloudPhoto(it,Modifier.fillMaxWidth().weight(1f))}
                    }
                }
            }
            Row(Modifier.fillMaxWidth().heightIn(min=48.dp).padding(horizontal=12.dp),
                verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)){
                if(covers.isEmpty() && !searching && !compact)
                    Icon(Icons.Outlined.Restaurant,null,Modifier.size(21.dp),tint=Muted)
                Column(Modifier.weight(1f)){
                    Text(place.s("place").placeText(),Modifier.semantics{heading()},fontWeight=FontWeight.Bold,
                        fontSize=if(compact)16.sp else 18.sp,lineHeight=if(compact)22.sp else 25.sp)
                    place.o("ratingSummary").s("branchCode").takeIf{it.isNotBlank()}?.let{Caption("分店编号 $it")}
                }
                Row(Modifier.background(Mint,RoundedCornerShape(20.dp)).padding(start=10.dp,end=5.dp,top=6.dp,bottom=6.dp),
                    verticalAlignment=Alignment.CenterVertically){
                    Text("进店",color=Jade,style=MaterialTheme.typography.titleSmall)
                    Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight,null,Modifier.size(18.dp),tint=Jade)
                }
            }
        }
        Column(Modifier.padding(start=12.dp,end=12.dp,bottom=10.dp),verticalArrangement=Arrangement.spacedBy(3.dp)){
            StoreSummary(b,place,searching)
            if(searching){
                val hits=place.rows("hits")
                val count=place.opt("hitCount") as? Int
                if(count!=null && count>=hits.size && count>0)Caption("本次找到 $count 道")
                hits.forEach{HorizontalDivider();DirectoryDish(b,it,compact)}
                val more=place.i("hitCount")-hits.size
                if(more>0)Secondary("再看 $more 道搜索结果",enabled=!b.busy){focus.clearFocus();d.enter(id,true)}
            }
        }
    }
}

@Composable
private fun DirectoryDish(b:Bites,x:J,compact:Boolean){
    val image=x.authorizedPhoto(photoTime(x.optJSONObject("media")))
    val focus=LocalFocusManager.current
    val d=b.discovery
    val active=x.active(b)
    val matches=active && x.optBoolean("matches")
    val show=d.photos && image!=null
    val stack=compact || LocalDensity.current.fontScale>1.3f
    val source=when{
        !active -> x.supplyNote()
        !matches -> x.s("matchReason").ifBlank{"不符合本餐条件"}
        else -> ""
    }
    fun details(){focus.clearFocus();b.go(Route.Detail,x)}
    PlanCard(Modifier.fillMaxWidth().padding(vertical=4.dp),padding=10.dp){
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(10.dp)){
            if(d.photos && !stack){
                if(show)CloudPhoto(image,Modifier.size(92.dp).clickable(enabled=!b.busy,onClickLabel="查看菜品",onClick=::details))
                else Box(Modifier.size(72.dp).background(Oat,RoundedCornerShape(12.dp)),contentAlignment=Alignment.Center){
                    Icon(Icons.Outlined.ImageNotSupported,"暂无可用图片",Modifier.size(28.dp),tint=Muted)
                }
            }
            Column(Modifier.weight(1f)){
                val detail=listOf(x.s("stall"),x.s("spec").ifBlank{"规格不详"}).filter(String::isNotBlank).joinToString(" · ")
                @Composable fun title(){
                    Text(x.s("name"),fontSize=16.sp,fontWeight=FontWeight.Bold,lineHeight=22.sp)
                }
                @Composable fun price(){
                    Text(x.mealPrice(),color=if(active)Jade else Muted,style=MaterialTheme.typography.titleSmall)
                }
                val link=Modifier.heightIn(min=48.dp)
                    .clickable(enabled=!b.busy,onClickLabel="查看菜品",role=Role.Button,onClick=::details)
                BoxWithConstraints(Modifier.fillMaxWidth()){
                    if(stack || maxWidth.value/LocalDensity.current.fontScale<242){
                        Column(Modifier.fillMaxWidth()){
                            Column(Modifier.fillMaxWidth().then(link),verticalArrangement=Arrangement.spacedBy(3.dp)){
                                if(show && stack)CloudPhoto(image,Modifier.fillMaxWidth().height(104.dp))
                                if(!show && stack && d.photos)Icon(Icons.Outlined.ImageNotSupported,"暂无可用图片",Modifier.size(18.dp),tint=Muted)
                                FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){title();price()}
                                Caption(detail)
                            }
                            RatingEntry(b,x.optJSONObject("ratingSummary"),x.id(),compact=true)
                        }
                    }else{
                        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(6.dp)){
                            Column(Modifier.weight(1f).then(link),verticalArrangement=Arrangement.spacedBy(6.dp)){
                                title()
                                Caption(detail)
                            }
                            Column(Modifier.widthIn(max=135.dp),horizontalAlignment=Alignment.End){
                                price()
                                RatingEntry(b,x.optJSONObject("ratingSummary"),x.id(),compact=true)
                            }
                        }
                    }
                }
                if(source.isNotBlank())Caption((if(!active && !x.isNull("priceCents"))"参考价 · " else "")+source)
                FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
                    Secondary(when(d.left){""->"加入对比";x.id()->"取消对比";else->"查看对比"},enabled=!b.busy){
                        focus.clearFocus()
                        when(d.left){
                            ""->d.first(x)
                            x.id()->d.first(null)
                            else->b.compare(obj("id" to d.left),x)
                        }
                    }
                    if(matches)Primary("选这道",enabled=!b.busy){focus.clearFocus();b.choose(x)}
                }
            }
        }
    }
}

@Composable
private fun Caption(label:String){
    Text(label,color=Muted,style=MaterialTheme.typography.bodySmall)
}
