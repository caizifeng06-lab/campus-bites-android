package cn.campusbites

internal fun privateMealInput(value:String) = Regex(
    """[@:/\\]|(?:\d[\s-]*){6}|地址|姓名|手机号|电话|宿舍|学号|收货|身份证|订单号|密码|密钥|微信|sk-""",
    RegexOption.IGNORE_CASE).containsMatchIn(value)

/** Merge only additional, reversible tags from the active vocabulary. No model-written prices,
 * items, dates, identifiers, or auto-dismissal of ambiguous local clauses. */
internal fun mergeAi(local:SpokenIntent,reply:J,lex:SpokenLexicon):SpokenIntent? {
    if(reply.keys().asSequence().toSet()!=setOf("softLikes","avoid","excludeYesterday"))return null
    fun allowed(key:String,menu:Set<String>):Set<String>?{
        val list=reply.optJSONArray(key)?:return null
        if(list.length()>menu.size)return null
        val values=List(list.length()){list.opt(it) as? String?:return null}
        return values.toSet().takeIf{it.size==values.size && menu.containsAll(it)}
    }
    val likes=allowed("softLikes",lex.tags)?:return null
    val avoided=allowed("avoid",lex.allergens)?:return null
    val yesterday=reply.opt("excludeYesterday") as? Boolean?:return null
    if("香辣" in likes && (local.strict || "不辣" in likes))return null
    return local.copy(softLikes=local.softLikes+(likes-setOf("清淡","不辣")),
        mustAvoid=local.mustAvoid+avoided,light=local.light || "清淡" in likes,
        strict=local.strict || "不辣" in likes,excludeYesterday=local.excludeYesterday || yesterday)
}
