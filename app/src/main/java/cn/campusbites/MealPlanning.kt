package cn.campusbites

import java.time.LocalDate

internal fun Profile.mealDefaults() =
    Filters(campus=campus, place=place, budget=budget ?: 15, demo=place.isEmpty())

internal fun Filters.switchPeriod(target:String):Filters {
    require(target in periods)
    return if(period==target) this else copy(
        period=target, skipped=emptyList(), seen=emptySet(), preferred="", chosen="")
}

internal fun Filters.forNextDay(profile:Profile) =
    profile.mealDefaults().copy(exclude=exclude - profile.avoids)

internal fun Filters.description(profile:Profile):String = buildList {
    add(period)
    add(if(demo) "教学样例" else place.ifBlank { campus+"校区" })
    add("${budget} 元以内")
    if(light) add("只看清淡")
    if(yesterday) add("排除昨天")
    if(profile.avoids.isNotEmpty()) add("长期避开"+profile.avoids.joinToString("、"))
    val temporary=exclude-profile.avoids
    if(temporary.isNotEmpty()) add("本餐避开"+temporary.joinToString("、"))
}.joinToString(" · ")

internal fun Filters.finishesMeal(record:Meal, old:Meal?, today:LocalDate)=
    old==null && record.offer.isNotBlank() && record.offer==chosen &&
        record.day==today.toString() && record.period==period

internal data class MealPreview(
    val trial:Filters, val before:Ranked?, val after:Ranked?,
    val savedFilters:Filters?, val savedTop:Ranked?
)

// Evaluate both sides with the same recorded meal so only the explicit action changes.
internal fun mealPreview(menu:List<Offer>, filters:Filters, person:Personal, today:LocalDate,
                         record:Meal, old:Meal?, keepExclusions:Boolean):MealPreview {
    val trial=filters.copy(skipped=emptyList(),preferred="",seen=emptySet(),chosen="")
    val before=person.put(record.copy(action=old?.action.orEmpty()))
    val after=person.put(record)
    val saved=if(filters.finishesMeal(record,old,today)) {
        if(keepExclusions) filters.forNextDay(person.profile) else person.profile.mealDefaults()
    } else null
    return MealPreview(trial,rank(menu,trial,before,today).top.firstOrNull(),
        rank(menu,trial,after,today).top.firstOrNull(),saved,
        saved?.let { rank(menu,it,after,today).top.firstOrNull() })
}
