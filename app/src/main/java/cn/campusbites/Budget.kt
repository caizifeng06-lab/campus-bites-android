package cn.campusbites

/** Only display and v1 compatibility use yuan. All arithmetic is in fen. */
internal fun parseFen(input:String,limit:Int=50000):Int? {
    if(!Regex("""[0-9]{1,4}(?:\.[0-9]{1,2})?""").matches(input))return null
    val whole=input.substringBefore('.').toInt()
    val fraction=input.substringAfter('.',"").padEnd(2,'0').toInt()
    return (whole*100+fraction).takeIf{it in 1..limit}
}
internal fun yuan(fen:Int):String = if(fen%100==0)(fen/100).toString()
    else (fen/100).toString()+"."+(fen%100).toString().padStart(2,'0')
internal fun J.limitCents(key:String="budget"):Int? =
    if(!isNull(key+"Cents"))s(key+"Cents").toIntOrNull() else parseFen(s(key),200000)
internal fun J.amountText(key:String="budget") =
    if(!isNull(key+"Cents"))limitCents(key)?.let(::yuan).orEmpty() else s(key)
internal fun J.setLimit(fen:Int?,key:String="budget",nullable:Boolean=false):J=apply {
    remove(key); remove(key+"Cents")
    if(fen==null){if(nullable)put(key,J.NULL)}
    else if(fen%100==0)put(key,fen/100)
    else put(key+"Cents",fen)
}
internal val MealScope.limitCents:Int? get()=fractionalBudgetCents ?: budget?.times(100)
internal fun MealScope.withLimit(fen:Int?)=copy(
    budget=fen?.takeIf{it%100==0}?.div(100),
    fractionalBudgetCents=fen?.takeIf{it%100!=0})
internal fun J.mealPrice() = if(isNull("priceCents")) "待核价" else "¥"+yuan(i("priceCents"))
