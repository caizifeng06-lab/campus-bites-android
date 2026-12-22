package cn.campusbites

import java.text.Normalizer

private val sensitiveMeal=Regex(
    """[@/\\]|(?:[\d一二三四五六七八九零〇幺][.·()—_-]*){6}|地址|姓名|手机|电话|宿舍|学号|收货|""" +
        """身份证|订单号|密码|密钥|微信|sk-|验证码|联系我|联系人|收件人|邮箱|qq号|银行卡""",
    RegexOption.IGNORE_CASE)
internal fun privateMealInput(value:String) = ':' in value || sensitiveMeal.containsMatchIn(
    Normalizer.normalize(value,Normalizer.Form.NFKC).filterNot { it.isWhitespace() || it.category==CharCategory.FORMAT })

internal fun assistantFailure(error:Exception):String {
    val reason=when {
        error is java.net.SocketTimeoutException -> "等待 AI 回复超时。"
        error !is CloudError -> "没有收到 AI 回复。"
        error.code=="check_personal_text" -> "这句话可能包含个人信息，请先删去。"
        error.status==429 && error.detail.optBoolean("exhausted") -> "本次 AI 额度已用完。"
        error.status==429 -> {
            val seconds=error.detail.optInt("retryAfter")
            if(seconds in 1..300)"请求较多，请在 $seconds 秒后再试。" else "请求较多，请稍后再试。"
        }
        error.status==504 -> "等待 AI 回复超时。"
        error.status==502 -> "无法核实 AI 建议。"
        else -> "没有收到 AI 回复。"
    }
    return reason+"已改用本机识别，请核对后再应用。"
}

internal fun assistantSummary(local:SpokenIntent,merged:SpokenIntent?):String {
    if(merged==null)return "AI 建议与原话或菜单不符，已改用本机识别。"
    val extra=buildList {
        if(merged.light && !local.light)add("清淡")
        if(merged.strict && !local.strict)add("严格不辣")
        if(merged.excludeYesterday && !local.excludeYesterday)add("排除昨天吃过的菜")
        (merged.mustAvoid-local.mustAvoid).forEach { add("避开"+it) }
        (merged.softLikes-local.softLikes).forEach { add("优先"+it) }
    }
    return if(extra.isEmpty())"DeepSeek 没有补充条件，请核对本机识别结果。"
    else "已结合 DeepSeek 建议，增加了"+extra.joinToString("、")+"。请核对后再应用。"
}

// Bind one suggested taste to one complete phrase only. Never resolve an allergy,
// an amount, a mixed clause or an ambiguous negation by trusting a model answer.
private val tastePhrases=mapOf(
    "少油" to Regex("(?:尽量|希望|想要)?(?:别|不要|不想吃|不喜欢|不爱吃|不想要)(?:那么|太|这么|特别)?油(?:腻|汪汪)?(?:的|了)?|油(?:再)?少(?:放)?(?:一点|点|些)"),
    "家常" to Regex("(?:想吃|来|想来)(?:点|些)?(?:家里做的|家里的味道|家常菜)"),
    "甜口" to Regex("(?:想吃|想来|来)(?:一点|点|些)?甜(?:甜的|的)")
)
internal fun tasteConfirmation(sentence:String,local:SpokenIntent,merged:SpokenIntent?):String? {
    if(merged==null)return null
    val q=local.unresolved.singleOrNull()?:return null
    if(q.reason!=SpokenRules.UNKNOWN || q.span.field!="unresolved" ||
        Regex("([两二三四五六七八九0-9]+个?人|一共|总价)").containsMatchIn(sentence))return null
    val phrase=sentence.substring(q.span.start,q.span.end).filterNot(Char::isWhitespace)
    return (merged.softLikes-local.softLikes).singleOrNull { tastePhrases[it]?.matches(phrase)==true }
}

/** Merge only additional, reversible tags from the active vocabulary. No model-written prices,
 * items, dates, identifiers, or auto-dismissal of ambiguous local clauses. */
internal fun mergeAi(local:SpokenIntent,reply:J,lex:SpokenLexicon,sentence:String=""):SpokenIntent? {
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
    if(("香辣" in likes || "香辣" in local.softLikes) && (local.strict || "不辣" in likes))return null
    if("清淡" in likes && local.sourceSpans.any { it.field=="not_light" })return null
    // Unknown negative clauses require clarification before a model can add the disputed preference.
    for(q in local.unresolved){
        if(q.span.end>sentence.length)continue
        val part=sentence.substring(q.span.start,q.span.end).filterNot(Char::isWhitespace)
        if(Regex("不|别|讨厌|反感|拒绝|避免|除了|以外|忌|不要").containsMatchIn(part) &&
            (likes.any { it in part || it=="香辣" && "辣" in part } ||
             avoided.any { it in part } || yesterday && "昨天" in part))return null
    }
    return local.copy(softLikes=local.softLikes+(likes-setOf("清淡","不辣")),
        mustAvoid=local.mustAvoid+avoided,light=local.light || "清淡" in likes,
        strict=local.strict || "不辣" in likes,excludeYesterday=local.excludeYesterday || yesterday)
}
