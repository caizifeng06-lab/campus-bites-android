package cn.campusbites

/** Local, user-initiated interpretation. No account, menu contents or conversation history. */
internal data class SpokenPlace(val name:String,val campus:String,val id:String?)
internal data class SpokenLexicon(
    val campuses:Set<String>, val periods:Set<String>, val tags:Set<String>,
    val allergens:Set<String>, val categories:Set<String>, val places:List<SpokenPlace>,
    val synonyms:Map<String,String>
)
internal data class SpokenSpan(val field:String,val start:Int,val end:Int)
internal data class SpokenQuestion(val span:SpokenSpan,val reason:String)
internal data class SpokenIntent(
    val campus:String?=null, val place:SpokenPlace?=null, val mealPeriod:String?=null,
    val budgetMaxCents:Int?=null, val softLikes:Set<String> = emptySet(),
    val mustAvoid:Set<String> = emptySet(), val avoidCategories:Set<String> = emptySet(),
    val light:Boolean=false, val strict:Boolean=false, val excludeYesterday:Boolean=false,
    val excludeYesterdayPlace:Boolean=false, val mode:String?=null,
    val unresolved:List<SpokenQuestion> = emptyList(), val sourceSpans:List<SpokenSpan> = emptyList()
)

internal object SpokenRules {
    const val LIMIT=200
    const val AMOUNT="想花多少钱？请明确本餐上限。"
    const val UNKNOWN="这部分还不能确定，请换个说法。"
    const val CONFLICT="这几项有冲突，请明确一个条件。"
    const val PLACE="这个地点无法唯一对应，请选择校区和地点。"
    private const val NUM="[零〇一二两三四五六七八九十百]+|[0-9]+"
    private val amount=Regex("""(?:预算(?:最多|上限|不超过|不超|是|为)?|最多|控制在|不超过|别超过|不要超过|不超|上限|少于|低于|不到|小于)?[¥￥]?($NUM)(?:[.点]([0-9零一二三四五六七八九]{1,2})|(块|元)([0-9一二三四五六七八九])(?:毛|角)?)?(?:块钱|块|元)?(?:以内|以下|之内|内)?""")
    private val clauses=Regex("""[^，,。；;！!？?\n\r]+""")
    private val hundred=Regex("""([一二两三四五])百(零[一二三四五六七八九]|[一二三四五六七八九]十[一二三四五六七八九]?)?""")
    private val tens=Regex("""([一二三四五六七八九]?)十([一二三四五六七八九]?)""")
    private val yesterdayPlace=Regex("""(?:不要去|不要|不想去|别去|不去|避开|排除)(?:昨天|昨日|昨晚)(?:吃过|吃饭|去过|吃|去)?的?(?:那家店|那一家|那家|那间|店铺|食堂|商家|店)""")
    private val yesterdayDish=Regex("""(?:(?:不要再吃|别再吃|不想再吃|不想吃|不要|不吃|别吃|别推荐|避开|排除)(?:昨天|昨日|昨晚)(?:吃过的|吃的|的|那)(?:那道菜|那道|道菜|菜品|菜)?|(?:昨天|昨日)(?:吃过的|吃的|的)(?:菜)?(?:不要|别推荐|不吃)了?|排除昨天)""")
    private val negative=Regex("""(?:不能加|不能吃|不想吃|不想要|不能有|不能碰|不要加|不要放|别推荐|别放|别加|别吃|不加|不放|不要|不吃|不含|避开|去掉|排除|忌口|忌|无)""")
    private val flavour=Regex("""(?:想吃点|想吃|喜欢|爱吃|偏好|吃|要)?(清淡|少油|甜口|家常|浓味|香辣|辣)(?:一点儿|一些|一点|点儿|点|的|味)?""")
    private val only=Regex("""(?:不要|不想吃|不接受)(清淡|不辣)以外的(?:菜|菜品)?""")
    private val strict=Regex("""(?:只看已确认不辣|一点辣(?:都|也)不要|完全不吃辣|严格不辣|不要放辣|不要加辣|不想吃辣|不能吃辣|不要辣|别放辣|不吃辣|不加辣|不辣)(?:的)?""")
    private val skip=Regex("""(?:能不能来点|今天|这顿|本餐|这餐|我|麻烦|请|还是|但是|不过|也|又|再|然后|帮我|来点)""")
    private val periods=listOf("今晚夜宵" to "夜宵","今早" to "早餐","早上" to "早餐","早饭" to "早餐",
        "午饭" to "午餐","中午" to "午餐","晚上" to "晚餐","今晚" to "晚餐","晚饭" to "晚餐","宵夜" to "夜宵")
    private val modes=mapOf("想换口味" to "explore","尝鲜模式" to "explore","换口味" to "explore",
        "试试新菜" to "explore","想尝鲜" to "explore","尝鲜" to "explore","熟悉模式" to "familiar","吃熟悉的" to "familiar")

    private fun digit(c:Char):Int = when (c) {
        '两'->2
        '〇'->0
        in '0'..'9'->c-'0'
        else -> "零一二三四五六七八九".indexOf(c)
    }
    private fun number(text:String):Int? {
        text.toIntOrNull()?.let { return it }
        if(text.length==1 && digit(text[0])>=0) return digit(text[0])
        hundred.matchEntire(text)?.let {
            val tail=it.groupValues[2].removePrefix("零")
            return digit(text[0])*100+if(tail.isEmpty())0 else number(tail)?:return null
        }
        tens.matchEntire(text)?.let {
            return (it.groupValues[1].firstOrNull()?.let(::digit) ?: 1)*10+
                (it.groupValues[2].firstOrNull()?.let(::digit) ?: 0)
        }
        return null
    }
    private fun cents(m:MatchResult):Int? {
        val yuan=number(m.groupValues[1])?.takeIf { it in 0..500 }?:return null
        val digits=m.groupValues[2].ifEmpty { m.groupValues[4] }.padEnd(2,'0')
        val value=yuan*100+digit(digits[0])*10+digit(digits[1])
        val less=listOf("不到","低于","少于","小于").any(m.value::startsWith)
        return (value-if(less)1 else 0).takeIf { it in 1..50000 }
    }

    // The only live adapter is local. Test doubles cannot substitute an ungrounded interpretation.
    fun checked(text:String,lexicon:SpokenLexicon,
                adapter:((String,SpokenLexicon)->SpokenIntent)?=null):SpokenIntent?=try {
        val expected=parse(text,lexicon)
        if(adapter==null)expected else adapter(text,lexicon).takeIf{it==expected}
    } catch (_:Exception) { null }

    fun parse(text:String,lexicon:SpokenLexicon):SpokenIntent {
        if(text.isBlank() || text.length>LIMIT || text.any{it.isISOControl() && it !in "\t\n\r"}) {
            val span=SpokenSpan("unresolved",0,text.length)
            return SpokenIntent(unresolved=listOf(SpokenQuestion(span,"请输入一到 200 字的选餐要求。")),sourceSpans=listOf(span))
        }
        val parser=Reader(lexicon)
        clauses.findAll(text).forEach { clause ->
            val positions=clause.range.filterNot { text[it].isWhitespace() }
            if(positions.isNotEmpty()) {
                val compact=positions.map { i->text[i].let { if(it in '０'..'９')'0'+(it-'０') else it } }.joinToString("")
                parser.read(compact,positions)
            }
        }
        return parser.finish(text.length)
    }

    private class Reader(val lex:SpokenLexicon) {
        val values=mutableMapOf<String,MutableMap<String,SpokenSpan>>()
        val issues=mutableListOf<SpokenQuestion>()
        val spans=mutableListOf<SpokenSpan>()
        val ingredients=lex.allergens.associateWith{it}+lex.synonyms.filterValues {it in lex.allergens}
        val categories=lex.categories.associateWith{it}+mapOf("面条" to "面食","面" to "面食").filterValues{it in lex.categories}
        val food=(ingredients+categories).filterKeys{it.isNotBlank()}
        val names=lex.places.map{it.name}.distinct().filter{it.isNotBlank()}.sortedByDescending{it.length}
        val times=(periods+lex.periods.map{it to it}).filter{it.second in lex.periods && it.first.isNotBlank()}
        fun record(key:String,value:String,span:SpokenSpan){
            values.getOrPut(key){linkedMapOf()}[value]=span
            spans+=span
        }
        fun ask(span:SpokenSpan,reason:String) {
            issues+=SpokenQuestion(span,reason)
            if(span !in spans)spans+=span
        }
        fun read(s:String,positions:List<Int>) {
            var cursor=0
            fun span(key:String,len:Int)=SpokenSpan(key,positions[cursor],positions[cursor+len-1]+1)
            fun accept(token:String,key:String,value:String=token) {
                record(key,value,span(key,token.length))
                cursor+=token.length
            }
            // Unsupported negations never fall through to matching a positive substring.
            if(listOf("以外","除了","不是不","不要不","并非","不一定","并不","或者","还是吃","或").any(s::contains)){
                val tag=only.matchEntire(s)?.groupValues?.get(1)
                if(tag!=null && tag in lex.tags) accept(s,if(tag=="清淡")"light" else "strict",tag)
                else ask(span("unresolved",s.length),UNKNOWN)
                return
            }
            while(cursor<s.length){
                val tail=s.substring(cursor)
                fun first(pattern:Regex)=pattern.matchAt(tail,0)?.value
                val meal=times.firstOrNull{tail.startsWith(it.first)}
                val site=lex.campuses.filter{it.isNotBlank() && tail.startsWith(it)}.maxByOrNull{it.length}
                val placeText=tail.removePrefix("去").removePrefix("在")
                val location=names.firstOrNull{placeText.startsWith(it)}
                val mode=modes.entries.firstOrNull{tail.startsWith(it.key)}
                val avoidPlace=first(yesterdayPlace)
                val avoidDish=first(yesterdayDish)
                val noHot=first(strict)
                val taste=flavour.matchAt(tail,0)
                val money=amount.matchAt(tail,0)
                val filler=first(skip)
                val list=restrictions(tail)
                when {
                    avoidPlace!=null -> accept(avoidPlace,"exclude_yesterday_place")
                    avoidDish!=null -> accept(avoidDish,"exclude_yesterday")
                    noHot!=null && "不辣" in lex.tags -> accept(noHot,"strict")
                    tail.startsWith("不要清淡") -> accept("不要清淡","not_light")
                    meal!=null -> accept(meal.first,"meal_period",meal.second)
                    site!=null -> accept(if(tail.startsWith(site+"校区"))site+"校区" else site,"campus",site)
                    location!=null -> accept(tail.take(tail.length-placeText.length)+location,"place_id",location)
                    mode!=null -> accept(mode.key,"mode",mode.value)
                    list!=null -> {
                        val (length,items)=list
                        for(item in items){
                            val key=if(item in lex.allergens)"must_avoid" else "avoid_categories"
                            record(key,item,span(key,length))
                        }
                        cursor+=length
                    }
                    taste!=null && (taste.groupValues[1] in lex.tags || taste.groupValues[1]=="辣" && "香辣" in lex.tags)->{
                        val tag=taste.groupValues[1]
                        accept(taste.value,if(tag=="清淡")"light" else "soft_likes",if(tag=="辣")"香辣" else tag)
                    }
                    money!=null && money.value!=money.groupValues[1] && cents(money)!=null &&
                        !Regex("""^(?:左右|[.点0-9])""").containsMatchIn(tail.drop(money.value.length))->
                        {
                            val value=checkNotNull(cents(money))
                            if(value<100)ask(span("unresolved",money.value.length),AMOUNT)
                            accept(money.value,"budget_max_cents",value.toString())
                        }
                    filler!=null -> cursor+=filler.length
                    else -> {
                        val reason=if(money!=null || listOf("便宜","预算","少花","十几","划算").any(tail::contains)) AMOUNT else UNKNOWN
                        ask(span("unresolved",tail.length),reason)
                        return
                    }
                }
            }
        }

        private fun restrictions(input:String):Pair<Int,List<String>>? {
            val prefix=negative.matchAt(input,0)?.value
            var pos=prefix?.length?:if(input.startsWith("对"))1 else 0
            val items=mutableListOf<String>()
            while(pos<input.length){
                val key=food.keys.filter{input.startsWith(it,pos)}.maxByOrNull{it.length}?:return null
                items+=food.getValue(key)
                pos+=key.length
                if(input.getOrNull(pos) !in listOf('、','和','跟','及'))break
                pos++
                if(pos==input.length)return null
            }
            if(items.isEmpty())return null
            if(prefix==null){
                val suffix=listOf("都不能吃","也不吃","过敏","也不要","不要","不吃","不能吃").firstOrNull{input.startsWith(it,pos)}?:return null
                pos+=suffix.length
            }
            return pos to items
        }

        fun finish(length:Int):SpokenIntent {
            fun single(key:String):String? {
                val all=values[key]?:return null
                if(all.size==1)return all.keys.single()
                all.values.forEach{ask(it,CONFLICT)}
                return null
            }
            val campus=single("campus")
            val place=single("place_id")?.let{name->
                lex.places.filter{it.name==name && (campus==null || it.campus==campus)}.singleOrNull()
                    ?.takeIf { !it.id.isNullOrBlank() }
                    ?:run {ask(values.getValue("place_id").getValue(name),PLACE);null}
            }
            val likes=values["soft_likes"]?.keys.orEmpty()
            if("not_light" in values)ask(values.getValue("not_light").values.first(),if("light" in values)CONFLICT else UNKNOWN)
            if("strict" in values && "香辣" in likes)ask(values.getValue("soft_likes").getValue("香辣"),CONFLICT)
            if(values.isEmpty() && issues.isEmpty())ask(SpokenSpan("unresolved",0,length),UNKNOWN)
            return SpokenIntent(campus,place,single("meal_period"),single("budget_max_cents")?.toInt(),
                likes,values["must_avoid"]?.keys.orEmpty(),values["avoid_categories"]?.keys.orEmpty(),
                "light" in values,"strict" in values,"exclude_yesterday" in values,"exclude_yesterday_place" in values,
                single("mode"),issues,spans)
        }
    }
}
