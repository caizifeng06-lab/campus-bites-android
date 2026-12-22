package cn.campusbites

data class Snapshot(val cfg:J, val scope:MealScope, val me:J, val rank:J, val menu:List<J>, val checkedChoice:J?=null,
                    val clockStartMillis:Long = -1L)

private fun publicRead(path:String):J = try { CloudApi.call(path) }
catch(e:CloudError){ if(e.status==401)throw CloudError(0,"anonymous") else throw e }

private fun bootstrap(campus:String):J{
    val cfg=publicRead("/v2/bootstrap"+if(campus.isEmpty()) "" else "?"+query("campus" to campus))
    if(cfg.i("schema_version")!=2 || cfg.i("minimumClient")>BuildConfig.VERSION_CODE)
        throw CloudError(0,"upgrade")
    checkPins(cfg,cfg)
    require(cfg.i("minimumClient")>0 && cfg.i("defaultBudget")>0 && cfg.s("campus")==campus)
    require(cfg.strings("campuses").isNotEmpty() && cfg.strings("periods").isNotEmpty())
    java.time.LocalDate.parse(cfg.s("day"))
    require(cfg.optLong("server_time")>0 && cfg.getJSONArray("budgets").length()>0)
    for(k in listOf("tags","allergens","spice","ratings","notes","actions","sorts","categories","placeTypes"))
        require(cfg.strings(k).none{it.isBlank()})
    return cfg
}

internal fun ratingFloor(data:J,floor:Long=0):Long{
    if(floor==0L && !data.has("rating_version"))return 0
    val value=data.opt("rating_version")
    if((value !is Long && value !is Int) || data.optLong("rating_version")<maxOf(1L,floor))
        throw CloudError(409,"stale_snapshot")
    return data.optLong("rating_version")
}

private fun reviewRoot(kind:String,id:String):String{
    if(kind !in listOf("offer","place") || !validId(id))throw CloudError(400,"unknown_target")
    return "/v2/reviews/$kind/$id"
}

internal fun reviewListPath(kind:String,id:String,sort:String,hasText:Boolean,previous:J?=null):String{
    if(sort !in listOf("recent","related","low"))throw CloudError(400,"bad_query")
    val path=reviewRoot(kind,id)+"?"+query("sort" to sort)+(if(hasText)"&hasText=true" else "")
    if(previous==null)return path
    val target=previous.o("target")
    if(target.id()!=id || target.s("kind")!=kind || previous.s("next").isBlank())
        throw CloudError(409,"stale_cursor")
    checkedReviewFilter(previous,sort,hasText)
    return path+"&"+query("cursor" to previous.s("next"))
}

/** The public rating summary is intentionally independent of the list filter. */
internal fun checkedReviewFilter(data:J,sort:String,hasText:Boolean,previous:J?=null):J{
    for(page in listOfNotNull(data,previous)){
        if(page.opt("preview")!=false || page.opt("hasText")!=hasText || page.opt("sort")!=sort)
            throw CloudError(409,"stale_cursor")
        if(hasText && page.rows().any{it.opt("comment") !is String || it.s("comment").isBlank()})
            throw CloudError(0,"invalid_response")
    }
    if(previous!=null && (previous.s("next").isBlank() || data.s("next")==previous.s("next")))
        throw CloudError(409,"stale_cursor")
    return data
}

internal fun reviewPreviewPath(kind:String,id:String)=
    reviewRoot(kind,id)+"?sort=recent&hasText=true&preview=true&limit=1"

internal fun checkedReviewPreview(data:J,kind:String,id:String):J{
    val page=reviewPage(data,id,kind)
    val rows=page.rows()
    if(page.opt("preview")!=true || page.opt("hasText")!=true || page.opt("sort")!="recent" ||
        page.opt("mineVisible") !is Boolean || !page.isNull("mine") || page.opt("next")!="" ||
        rows.size>1 || page.o("summary").i("count") < rows.size+(if(page.optBoolean("mineVisible"))1 else 0) ||
        rows.any{it.opt("mine")!=false || it.opt("comment") !is String || it.s("comment").isBlank() ||
            it.optLong("at")<=0L || it.has("reason") || it.has("appeal")})
        throw CloudError(0,"invalid_response")
    return page
}

private fun page(cfg:J,f:MealScope,row:J){
    ratingFloor(row,ratingFloor(cfg))
    checkPins(cfg,row)
    require(row.s("day")==f.day && row.s("period")==f.period && row.s("campus")==f.campus)
}
fun readMenu(cfg:J,f:MealScope):List<J>{
    val menu=mutableListOf<J>()
    var header:J?=null
    var version=""
    var total=-1
    do{
        val p=publicRead("/v1/menus?"+f.params()+"&limit=100&offset="+menu.size+
            if(version.isEmpty())"" else "&"+query("version" to version))
        page(cfg,f,p)
        if(total<0){
            header=p
            total=p.getInt("total")
            version=p.getString("version")
            require(total in 0..50000 && version.isNotBlank())
        }
        if(p.opt("rating_version")!=header?.opt("rating_version"))throw CloudError(409,"changed")
        require(p.s("version")==version && p.getInt("offset")==menu.size && total==p.getInt("total"))
        val rows=p.rows()
        require(rows.size==minOf(100,total-menu.size))
        rows.forEach{ checkOffer(it,f,false) }
        menu+=rows
    }while(menu.size<total)
    require(menu.map{it.id()}.distinct().size==menu.size)
    return DirectorySnapshot(menu.sortedByDescending{it.s("status")=="供应"},header)
}

fun readItem(cfg:J,f:MealScope,id:String):J {
    if(!validId(id)) throw CloudError(404,"offer_gone")
    val p=publicRead("/v2/offers/"+id+"?"+f.params())
    page(cfg,f,p)
    return p.o("item").also{ checkOffer(it,f,false);require(it.id()==id) }
}
internal fun validDifference(rows:List<J>,amount:Any?,now:Long):Boolean {
    if(rows.size!=2 || rows[0].id()==rows[1].id())return false
    val same=rows.first().s("spec").isNotBlank() && rows.first().s("spec")==rows.last().s("spec")
    if(!same || rows.any{ it.s("status")!="供应" || it.s("supplyState")!="verified" ||
            it.optLong("expiresAt")<=now || it.isNull("priceCents") })return amount===J.NULL
    return amount is Int && amount==rows.first().i("priceCents")-rows.last().i("priceCents")
}

internal fun J.acceptMatch(fact:J){
    if(fact.id()!=id() || fact.opt("revision")!=opt("revision") ||
        fact.opt("matches") !is Boolean || fact.s("matchReason").isBlank())throw CloudError(409,"changed")
    put("matches",fact.getBoolean("matches"))
    put("matchReason",fact.s("matchReason"))
}

internal fun matchOffers(cfg:J,f:MealScope,session:String?,rows:List<J>){
    val context=f.request().apply {pins.forEach{put(it,cfg.get(it))}}
    val refs=rows.map{obj("id" to it.id(),"revision" to it.i("revision"))}
    val response=CloudApi.call("/v2/selection/inspect",obj("context" to context,"offers" to refs),session)
    page(cfg,f,response)
    val matches=response.rows()
    if(rows.size!=matches.size)throw CloudError(0,"invalid_response")
    rows.zip(matches).forEach{(item,fact)->item.acceptMatch(fact)}
}

fun readCompare(cfg:J,f:MealScope,left:String,right:String):J{
    val p=publicRead("/v2/compare?"+f.params()+"&"+query("left" to left,"right" to right))
    page(cfg,f,p)
    require(p.rows().map{it.id()}==listOf(left,right) && p.has("differenceCents"))
    p.rows().forEach{checkOffer(it,f,false)}
    require(validDifference(p.rows(),p.opt("differenceCents"),p.optLong("server_time")))
    return p
}
fun readRank(cfg:J,f:MealScope,session:String?,choice:J?=null):J{
    val body=if(choice!=null) f.context(cfg,choice).put("action","confirm").put("offer",choice.id()) else f.request()
    pins.forEach{body.put(it,cfg.get(it))}
    val p=CloudApi.call("/v2/selection",body,session)
    page(cfg,f,p)
    require(p.s("state") in listOf("ok","filtered","pending","exhausted") && (p.o("effective").limitCents()?:0) in 1..50000)
    require(p.getJSONArray("items").length()<=3 && (p.s("state")=="ok")==p.rows().isNotEmpty())
    p.rows().forEach{
        checkOffer(it,f,true)
        require(it.optLong("expiresAt")>p.optLong("server_time") && it.s("status")=="供应")
    }
    if(choice!=null) require(p.rows().single().id()==choice.id())
    return p
}
fun readMe(session:String):J=CloudApi.call("/v2/me",null,session).also{
    require(it.s("uid").isNotBlank() && it.s("user").isNotBlank() && it.opt("revision") is Int && it.getInt("revision")>=0)
    require(it.s("role") in listOf("student","maintainer"))
    for(k in listOf("favorites","blocked","history","meals","scopes")) it.getJSONArray(k)
    it.getJSONObject("profile")
}

/** The personal ledger projects current photo permissions onto immutable meals. */
internal fun checkReceiptMedia(cfg:J,me:J){
    if(!me.has("meals"))return
    fun sameVersion(a:Any?,b:Any?)=(a is Int || a is Long) && (b is Int || b is Long) &&
        (a as Number).toLong()==(b as Number).toLong()
    val home=me.s("campus").ifBlank{cfg.strings("campuses").firstOrNull().orEmpty()}
    if(me.optJSONArray("meals")==null || !sameVersion(me.opt("media_version"),cfg.opt("media_version")) ||
        !sameVersion(me.opt("catalog_version"),cfg.opt("catalog_version")) ||
        (home==cfg.s("campus") && !sameVersion(me.opt("config_version"),cfg.opt("config_version"))) ||
        me.rows("meals").any{row->
            val offer=row.s("offer")
            if(offer.isBlank()) !row.isNull("media")
            else !sameVersion(row.opt("media_version"),cfg.opt("media_version")) ||
                (!row.isNull("media") && row.o("media").s("offerId")!=offer)
        }) throw CloudError(409,"stale_snapshot")
}

fun loadSnapshot(session:String?,want:MealScope,catalog:Boolean,followClock:Boolean=false,identity:J?=null,deferRank:Boolean=false,selected:J?=null):Snapshot {
    var me=identity?:session?.let(::readMe)?:J()
    val campus=want.campus.ifEmpty{me.o("profile").s("campus")}.ifEmpty{bootstrap("").strings("campuses").first()}
    val clockStartMillis=android.os.SystemClock.elapsedRealtime()
    val cfg=bootstrap(campus)
    if(session!=null){
        try{checkReceiptMedia(cfg,me)}catch(e:CloudError){
            val newer=readMe(session)
            if(newer.s("uid")!=me.s("uid") || newer.i("revision")<me.i("revision"))throw e
            checkReceiptMedia(cfg,newer)
            me=newer
        }
    }
    val period=if(want.period.isEmpty() || followClock)cfg.s("currentPeriod").ifEmpty{cfg.strings("periods").first()} else want.period
    val f=want.enter(campus,cfg.s("day"),period)
    val rank=if(deferRank)J() else readRank(cfg,f,session)
    // A dish picked in Discover need not be in the top three. Verify it separately.
    val verify=!deferRank && selected!=null && want==f && rank.rows().none{it.id()==selected.id()}
    val checked=if(verify)try{
        readRank(cfg,f,session,selected).rows().single()
    }catch(e:CloudError){
        if(e.status!=404 && e.status!=409)throw e
        null
    }else null
    val menu=if(catalog || (verify && checked==null))readMenu(cfg,f) else emptyList()
    return Snapshot(cfg,f,me,rank,menu,checked,clockStartMillis)
}
