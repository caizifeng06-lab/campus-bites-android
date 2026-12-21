package cn.campusbites

// Teaching data uses whole yuan. Null denotes an unverified field.
data class Dish(
    val id: String, val name: String, val stall: String, val price: Int?,
    val light: Boolean, val peanut: Boolean?,
    val verified: Boolean = true, val available: Boolean = true
)

data class Request(
    val budget: Int = 15, val lightOnly: Boolean = false, val avoidPeanut: Boolean = false,
    val skipped: Set<String> = emptySet(), val nearStall: String? = null
)

fun eligible(d: Dish, q: Request): Boolean {
    if (!d.verified) return false
    if (!d.available) return false
    if (d.id in q.skipped) return false
    val price = d.price ?: return false
    if (price > q.budget) return false
    if (q.lightOnly && !d.light) return false
    if (q.avoidPeanut && d.peanut != false) return false
    return true
}

fun select(menu: List<Dish>, q: Request): List<Dish> =
    menu.filter { eligible(it, q) }
        .sortedWith(compareByDescending<Dish> { it.stall == q.nearStall }
            .thenBy { it.price }.thenBy { it.id })
        .take(3)

val sample = listOf(
    Dish("01", "番茄滑蛋饭", "03", 10, true, false),
    Dish("02", "香菇滑鸡饭", "03", 14, true, false),
    Dish("03", "宫保鸡丁饭", "06", 12, false, true),
    Dish("04", "菌菇汤面", "08", 13, true, null),
    Dish("05", "黑椒牛柳饭", "06", 15, false, false),
    Dish("06", "清蒸鲈鱼饭", "05", 18, true, false),
    Dish("07", "豉汁排骨饭", "03", 16, false, false)
)
