package cn.campusbites

import java.math.BigDecimal
import java.net.URLEncoder
import org.json.JSONArray
import org.json.JSONObject

typealias J=JSONObject
typealias A=JSONArray

fun obj(vararg values:Pair<String,Any?>):J=J().apply{
    values.forEach{(key,value)->put(key,when(value){
        null->J.NULL
        is Collection<*> -> A(value)
        else -> value
    })}
}
fun J.s(k:String)=if(isNull(k)) "" else optString(k)
fun J.i(k:String)=optInt(k,0)
fun J.o(k:String)=optJSONObject(k)?:J()
fun J.rows(k:String="items"):List<J> = optJSONArray(k)?.let { a->List(a.length()){a.getJSONObject(it)} } ?: emptyList()
fun J.strings(k:String):List<String> = optJSONArray(k)?.let { a->List(a.length()){a.getString(it)} } ?: emptyList()
fun J.id()=s("id")
fun J.money()=if(isNull("priceCents")) "待核价" else "¥"+BigDecimal.valueOf(optLong("priceCents"),2).stripTrailingZeros().toPlainString()
// Keep catalog identities intact. Presentation does not include the lab namespace.
internal fun String.placeText()=if(endsWith("·演示"))removeSuffix("·演示")+"（演示）" else this
internal fun String.originText()=this
internal fun J.isDemoDish()=s("place").endsWith("·演示") ||
    listOf(s("source"),s("supplySource")).any{it.startsWith("隔离演示") || it=="隔离测试"}
fun J.location()=listOf(s("place").placeText(),s("floor"),s("stall")).filter{it.isNotBlank()}.distinct().joinToString(" · ")
fun query(vararg pairs:Pair<String,String>)=pairs.joinToString("&") { (k,v)->k+"="+URLEncoder.encode(v,"UTF-8") }
val pins=listOf("catalog_version","media_version","config_version")
fun checkPins(a:J,b:J){
    fun valid(value:Any?)=value is Int || value is Long
    if (a.opt("schema_version")!=2 || b.opt("schema_version")!=2 ||
        pins.any { !valid(a.opt(it)) || !valid(b.opt(it)) || a.optLong(it)<0 || a.optLong(it)!=b.optLong(it) })
        throw CloudError(409,"changed")
}
fun validId(value:String)=Regex("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}").matches(value)
internal fun validQuote(x:J):Boolean {
    if(!x.has("priceCents"))return false
    if(x.isNull("priceCents"))return x.isNull("price")
    val cents=x.opt("priceCents") as? Int ?: return false
    if(cents !in 0..99999)return false
    if(!x.has("price"))return true
    val yuan=x.opt("price") as? Number ?: return false
    return yuan.toString().toBigDecimalOrNull()?.compareTo(BigDecimal.valueOf(cents.toLong(),2))==0
}

// The course projection is a priced choice, never evidence of a supply or ingredient check.
internal fun J.isCourseQuote()=s("supplyState")=="course" && s("supplySource")=="课程参考" &&
    s("kind")=="校内" && s("status")=="供应" && (opt("verifiedAt")==0 || opt("verifiedAt")==0L) &&
    s("ingredientState")=="unknown" && optJSONArray("knownFree")?.length()==0 &&
    !isNull("priceCents") && validQuote(this) && optLong("expiresAt")>0

internal fun J.selectableSupply(legacy:Boolean=false)=isCourseQuote() ||
    (if(legacy)optString("supplyState","verified") else s("supplyState"))=="verified"

fun checkOffer(x:J,f:MealScope,active:Boolean){
    if(!x.isNull("media") && !x.o("media").s("url").startsWith("/v2/media/"+x.id()+"/")) x.put("media",J.NULL)
    if (!validId(x.id()) || x.s("name").isBlank() || x.s("place").isBlank() ||
        x.s("campus")!=f.campus || x.s("source").isBlank() || x.s("kind").isBlank() ||
        x.s("status").isBlank() || x.opt("revision") !is Int || x.i("revision")<0 ||
        !validQuote(x) ||
        (x.s("supplyState")=="course" && !x.isCourseQuote()) ||
        (active && (x.s("status")!="供应" || !x.selectableSupply(legacy=true) || x.s("checked")!=f.day || x.s("period")!=f.period ||
            x.isNull("priceCents") || (!x.isCourseQuote() && x.optLong("verifiedAt")<=0) || x.optLong("expiresAt")<=x.optLong("verifiedAt"))))
        throw CloudError(0,"invalid_response")
}

enum class Route(val title:String,val link:String,val locked:Boolean=true,val needsItem:Boolean=false){
    Home("选餐","home",false),Discover("发现","discover",false), Ai("AI 选餐","ai",false), Detail("详情","detail",false),
    Compare("比较","compare",false), Records("记录","records"),Mine("我的","me"),Report("报表","report"),
    Profile("口味档案","profile"), Favorite("收藏","favorite",true,true), Block("避雷","block",true,true),
    Eat("确认吃过","eat",true,true), Manual("手填记餐","manual"), Yesterday("排除昨天","yesterday"),
    History("推荐历史","history"),Feedback("反馈","feedback"),Correction("纠错","correction",true,true),
    OfferReviews("菜品口碑","offer-reviews",false),WriteOffer("评这道菜","write-offer-review"),
    PlaceReviews("店铺口碑","place-reviews",false),WritePlace("写评价","write-place-review"),
    MyReviews("我的评价","my-reviews"),
    RatingQueue("评价审核","rating-queue"),
    Groups("维护小组","groups"),Changes("纠错进度","changes"),Review("审核","review"),Marks("收藏与避雷","marks"),
    Lists("清单","lists"),Plans("饮食计划","plans"),Room("一起吃","rooms"),Heat("食堂热度","heat"),
    Photo("照片维护","photo",true,true)
}

fun routeOf(link:String)=Route.entries.firstOrNull{it.link==link}
data class Target(val route:Route,val item:J?=null,val id:String=item?.id().orEmpty())
enum class Gate{Welcome,Login,Register,App}

data class MealScope(val campus:String="",val day:String="",val period:String="",val budget:Int?=null,
    val place:String?=null,val light:Boolean=false,val strict:Boolean=false,val yesterday:Boolean=false,
    val exclude:Set<String> = emptySet(), val skipped:List<String> = emptyList(),val seen:Set<String> = emptySet(),
    val action:String="rank",val previous:String="",val explore:Boolean=false,val lockTag:String="",
    val anchor:String="",val yesterdayPlace:Boolean=false,val avoidCategories:Set<String> = emptySet(),
    val softLikes:Set<String> = emptySet(),val fractionalBudgetCents:Int?=null){
    fun exploring(on:Boolean,tag:String="",source:String="")=copy(explore=on,
        lockTag=if(on)tag else "",anchor=if(on)source else "",action="rank",previous="",seen=emptySet())
    fun enter(c:String,d:String,p:String)=when {
        d!=day -> MealScope(c,d,p,exclude=exclude)
        c!=campus || p!=period -> copy(campus=c,period=p,place=place.takeIf{c==campus},
            skipped=emptyList(),seen=emptySet(),action="rank",previous="")
        else -> this
    }
    fun request()=obj("campus" to campus,"day" to day,"period" to period,"light" to light,
        "strict" to strict,"exclude" to exclude,"yesterday" to yesterday,"skipped" to skipped,
        "seen" to seen,"action" to action).apply {
        if(explore)put("explore",true)
        if(lockTag.isNotEmpty())put("lockTag",lockTag)
        if(anchor.isNotEmpty())put("anchor",anchor)
        if(yesterdayPlace)put("yesterdayPlace",true)
        if(avoidCategories.isNotEmpty())put("avoidCategories",A(avoidCategories))
        if(softLikes.isNotEmpty())put("softLikes",A(softLikes))
        put("moneyVersion",2)
        setLimit(limitCents)
        place?.let{put("place",it)}
        if(previous.isNotEmpty())put("previous",previous)
    }
    fun params()=query("campus" to campus,"day" to day,"period" to period)
    fun context(config:J,item:J)=request().apply{
        pins.forEach{put(it,config.get(it))}
        put("revision",item.getInt("revision"))
    }
}

// Use relative delays from the same service snapshot, independent of the device wall clock.
fun refreshAfter(config:J,offers:List<J>):Long{
    val now=config.optLong("server_time")
    val seconds=Math.floorMod(now+(config.i("utcOffset")-config.i("dayStart"))*60L,86400L)
    var earliest=86400L-seconds
    val slots=config.o("slots")
    for(key in slots.keys()){
        val times=slots.optJSONArray(key)?:continue
        for(i in 0 until times.length()){
            val delta=times.optInt(i)*60L-seconds
            if(delta>0)earliest=minOf(earliest,delta)
        }
    }
    for(row in offers){
        val permission=row.o("media").optLong("validUntil")
        if(permission>now)earliest=minOf(earliest,permission-now)
        val ingredients=row.optLong("ingredientExpiresAt")
        if(ingredients>now)earliest=minOf(earliest,ingredients-now)
        val end=row.optLong("expiresAt")
        if(end>0)earliest=minOf(earliest,end-now)
    }
    return maxOf(1L,earliest)
}
