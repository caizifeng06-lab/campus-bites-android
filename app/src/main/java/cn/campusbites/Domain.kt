package cn.campusbites

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.time.LocalDate
import java.util.UUID
import kotlin.math.roundToInt

val codec = Json { ignoreUnknownKeys = true; encodeDefaults = true }
val periods = listOf("早餐","午餐","晚餐","夜宵")
val flavors = listOf("清淡","家常","浓味","香辣","少油","甜口")
val allergens = listOf("花生","香菜","牛肉","海鲜","鸡蛋","猪肉")
fun String.toggledIn(set: Set<String>) = if (this in set) set - this else set + this
fun cents(x: Double) = (x * 100).roundToInt()
fun money(x: Double?): String = if (x == null) "待核价" else "¥" + x.toBigDecimal().stripTrailingZeros().toPlainString()

@Serializable
data class Offer(
    val name:String, val place:String, val stall:String="", val price:Double?=null,
    val campus:String="粤海", val spec:String="", val date:String="", val source:String="",
    val url:String="", val category:String="其他", val delivery:String="",
    val id:String="", val kind:String="校内", val tags:Set<String> = emptySet(),
    val knownFree:Set<String> = emptySet(), val period:String="", val checked:String="",
    val revision:Int=0, val status:String="待核实", val art:Int = -1, val verifiedAt:Long=0L
) {
    val demo get() = kind=="示例"
    val window get() = listOf(campus.trim(),place.trim(),stall.trim())
    val specificWindow get() = stall.isNotBlank() && !ambiguousStall.containsMatchIn(stall.trim())
    fun sameWindow(other:Offer) = specificWindow && window==other.window
    val location get() = listOf(place,stall).filter { it.isNotBlank() }.joinToString(" · ")
    fun valid(day:String, meal:String) = if(demo) status=="供应" && (period.isEmpty() || (period==meal && day==checked))
        else status=="供应" && day==checked && period==meal
}

private val ambiguousStall = Regex("^[一二三四五六0-9]+楼$|[、,，/]|[一二三四五六七八九十0-9]号?[-至~—和及][一二三四五六七八九十0-9]|教师窗口|花宝街|广式夜茶")

fun decodeMenu(raw:String, kind:String):List<Offer> =
    codec.decodeFromString<List<Offer>>(raw).map { item ->
        val key=listOf(kind,item.campus,item.place,item.stall,item.name,item.spec,item.url,item.price).joinToString("|")
        item.copy(kind=kind,id=UUID.nameUUIDFromBytes(key.toByteArray()).toString())
    }.distinctBy { it.id }

val demoMenu by lazy {
    sample.mapIndexed { i,d ->
        val tags = listOf(setOf("清淡","家常"),setOf("清淡","少油"),setOf("香辣","浓味"),
            setOf("清淡","少油"),setOf("浓味"),setOf("清淡","少油"),setOf("浓味","家常"))[i]
        val contains = listOf(setOf("鸡蛋"),emptySet(),setOf("花生"),setOf("香菜"),setOf("牛肉"),
            setOf("海鲜"),setOf("猪肉"))[i]
        Offer(d.name,"一食堂","${d.stall} 号窗口",d.price?.toDouble(),spec="份",source="教学样例",
            date="2026-12-21",category=if(i==3)"面食" else "饭类",id=d.id, kind="示例",
            tags=tags,knownFree=if(d.peanut==null) emptySet() else allergens.toSet()-contains,
            status="供应",art=if(i==6)17 else i)
    }
}
@Serializable
data class Profile(val campus:String="粤海",val place:String="",val budget:Int?=null,
    val likes:Set<String> = emptySet(),val avoids:Set<String> = emptySet(),val spice:String="")
@Serializable
data class Meal(val id:String=UUID.randomUUID().toString(),val offer:String="",val name:String,
    val location:String="",val price:Double?=null,val day:String,val period:String,
    val rating:String="",val note:String="",val action:String="",val source:String="手动录入",
    val at:Long=System.currentTimeMillis(),val comment:String="")
@Serializable
data class History(val day:String,val period:String,val ids:List<String>,val chosen:String="")
@Serializable
data class Personal(val version:Int=1,val profile:Profile=Profile(),val favorites:Set<String> = emptySet(),
    val blocked:Set<String> = emptySet(),val meals:List<Meal> = emptyList(),val history:List<History> = emptyList()) {
    fun put(m:Meal) = copy(meals=(meals.filterNot { it.id==m.id }+m).sortedByDescending { it.at })
    val hidden get()=blocked + meals.filter { it.action=="只避开这道菜" }.map { it.offer }
    val lessOil get() = meals.any { it.action=="以后少油" }
    fun valid() = version==1 && (profile.budget==null || profile.budget in 1..500) &&
        meals.map{it.id}.distinct().size==meals.size && meals.all {
            it.name.isNotBlank() && it.name.length<=100 && it.period in periods &&
                runCatching { LocalDate.parse(it.day) }.isSuccess && (it.price==null || it.price in 0.0..10000.0)
        } && history.all { it.ids.size<=3 }
}
data class Filters(val campus:String="粤海",val place:String="",val period:String="午餐",val budget:Int=15,
    val light:Boolean=false,val exclude:Set<String> = emptySet(),val yesterday:Boolean=false,
    val demo:Boolean=true,val skipped:List<String> = emptyList(),val seen:Set<String> = emptySet(),
    val preferred:String="",val chosen:String="")

data class Ranked(val item:Offer,val reasons:List<String>,val score:Int)
data class Ranking(val results:List<Ranked>,val failures:Map<String,Int>,val nextPrice:Double?,val nextName:String) {
    val top get() = results.take(3)
}
fun rank(menu:List<Offer>, f:Filters, p:Personal, day:LocalDate):Ranking {
    val avoid=p.profile.avoids+f.exclude
    val priorDay=day.minusDays(1).toString()
    val latest=p.meals.filter { it.day in day.minusDays(3).toString()..day.toString() }
    // A menu ID includes the window and price. The same dish can appear at other windows.
    fun Offer.dishKey()=Triple(name.trim(),category.trim(),spec.trim())
    val yesterday=if(f.yesterday) latest.filter { it.day==priorDay } else emptyList()
    val priorIds=yesterday.map { it.offer }.filter { it.isNotBlank() }.toSet()
    val priorDishes=menu.filter { it.id in priorIds }.map { it.dishKey() }.toSet()
    val typedYesterday=yesterday.filter { it.offer.isBlank() }.map { it.name.trim() }.toSet()
    val recent=latest.map{it.offer}.toSet()
    val last=menu.find { it.id==f.skipped.lastOrNull() }
    val errors=mutableMapOf<String,Int>()
    var alternative:Offer?=null
    val candidates=menu.filter { (it.demo || (it.campus==f.campus && it.kind=="校内")) && it.demo==f.demo && (f.place==""||it.place==f.place) }
    val ranks=candidates.mapNotNull { o ->
        val price=o.price
        val reason=when {
            !o.valid(day.toString(),f.period) -> "本餐供应未确认"
            price==null -> "缺少价格"
            o.id in f.skipped -> "本餐已跳过"
            o.id in p.hidden -> "已避雷"
            !o.knownFree.containsAll(avoid) -> "忌口冲突或配料未知"
            f.light && "清淡" !in o.tags -> "不符合清淡要求"
            f.yesterday && (o.id in priorIds || o.dishKey() in priorDishes || o.name.trim() in typedYesterday ||
                (o.spec.isNotBlank() && "${o.name}（${o.spec}）" in typedYesterday)) -> "昨天已吃过"
            o.id in f.seen -> "本轮已看过"
            cents(price)>f.budget*100 -> {
                if (alternative==null || price<alternative!!.price!!) alternative=o
                "超出预算"
            }
            else -> null
        }
        if(reason!=null) { errors[reason]=(errors[reason]?:0)+1;return@mapNotNull null }
        val hits=o.tags.intersect(p.profile.likes)
        // Ratings are journal entries. Only explicit actions may change long-term preferences.
        val noSpice=p.profile.spice=="不辣" && "香辣" in o.tags
        val moreSpice=p.profile.spice=="爱辣" && "香辣" in o.tags
        val goodOil=p.lessOil && "少油" in o.tags
        val points=hits.size*3+(if(o.id in p.favorites) 2 else 0)+(if(goodOil) 6 else 0)+
            (if(o.id in recent) -2 else 0)+(if(noSpice) -4 else if(moreSpice) 3 else 0)
        val details=buildList {
            if(last!=null) add(when {
                o.sameWindow(last) -> "同窗口替换"
                !o.specificWindow || !last.specificWindow -> "窗口待核实"
                else -> "换到其他窗口"
            })
            if(goodOil) add("按你的反馈优先少油")
            if(hits.isNotEmpty()) add("偏好"+hits.joinToString("、"))
            if(moreSpice) add("口味偏辣")
            if(o.id in p.favorites) add("已收藏")
            if(o.id in recent) add("近期吃过")
            if(f.light) add("清淡")
            if(f.yesterday) add("昨日未记录")
            if(avoid.isNotEmpty()) add("已筛除忌口和未知项")
            add("预算内")
        }
        Ranked(o,details,points)
    }.sortedWith(compareByDescending<Ranked>{it.item.id==f.preferred}
        .thenByDescending { last!=null && it.item.sameWindow(last) }
        .thenByDescending { if(last==null) it.score else 0 }.thenBy{it.item.price}.thenBy{it.item.id})
    return Ranking(ranks,errors,alternative?.price,alternative?.name.orEmpty())
}

@Serializable
data class Change(val item:Offer,val operation:String,val proof:String,val author:String,
    val at:Long=System.currentTimeMillis(),val result:String="待审核",val reviewer:String="",
    val explanation:String="",val reviewed:Long=0,val old:Offer?=null,val id:String=UUID.randomUUID().toString())
@Serializable
data class Directory(val changes:List<Change> = emptyList(),val members:Set<String> = emptySet()) {
    fun entries(base:List<Offer>):List<Offer> {
        val items=base.associateBy{it.id}.toMutableMap()
        val suspended=mutableMapOf<List<String>,String>()
        changes.asReversed().filter{it.result=="已采纳"}.forEach { change ->
            val o=change.item
            if(change.operation in windowActions) {
                if (o.specificWindow) {
                    if (change.operation=="窗口复业") suspended.remove(o.window)
                    else suspended[o.window]=change.operation
                }
                items.replaceAll { _,row ->
                    if(row.sameWindow(o) || row.id==o.id) row.copy(
                        status=if(change.operation=="窗口复业")"待核实" else change.operation,
                        checked=o.checked,period=o.period,revision=row.revision+1) else row
                }
            } else {
                // Old installations may have accepted an insertion during a closure.
                val status=suspended[o.window]
                items[o.id]=if(status!=null) o.copy(status=status) else o
            }
        }
        return items.values.toList()
    }
    fun review(id:String,ok:Boolean,by:String,reason:String,base:List<Offer>):Directory {
        require(by in members && reason.isNotBlank()) {"请先加入维护组并填写审核理由"}
        val c=changes.first{it.id==id}
        require(c.result=="待审核")
        val old=entries(base).find{it.id==c.item.id}
        val windowState=changes.firstOrNull {
            it.result=="已采纳" && it.operation in windowActions && it.item.sameWindow(c.item)
        }
        val closed=windowState!=null && windowState.operation!="窗口复业"
        val staleNewDish=old==null && windowState!=null && c.at<=windowState.reviewed
        val conflict=(old?.revision?:0)!=c.item.revision ||
            (c.operation in windowActions && (old==null || !old.specificWindow)) ||
            (old!=null && old.window!=c.item.window) ||
            (c.operation !in windowActions && (closed || staleNewDish || old?.status in setOf("窗口暂停","窗口关闭")))
        val result=when { !ok -> "已驳回";conflict -> "版本冲突";else -> "已采纳" }
        val updated=c.copy(result=result,reviewer=by,explanation=reason,old=old,
            reviewed=System.currentTimeMillis(),item=c.item.copy(revision=c.item.revision+1))
        // Apply changes in review order, not in the order in which they were proposed.
        return copy(changes=listOf(updated)+changes.filterNot {it.id==id})
    }
}

val windowActions = listOf("窗口暂停","窗口关闭","窗口复业")
