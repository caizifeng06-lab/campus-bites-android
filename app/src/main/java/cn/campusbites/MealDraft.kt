package cn.campusbites

import androidx.compose.runtime.*

/** Only held by the live ViewModel, never bundled or serialized. */
internal class MealDraft(
    private val owner:String,
    private val base:Int,
    private val scope:MealScope,
    private val offer:J?,
    previous:J?
){
    private val meal=previous?.id().orEmpty()
    private val old=previous ?: J()
    val name=mutableStateOf(old.s("name"))
    val pasted=mutableStateOf(false)
    val price=mutableStateOf(if(old.isNull("priceCents")) "" else old.money().removePrefix("¥"))
    val day=mutableStateOf(previous?.s("day") ?: scope.day)
    val period=mutableStateOf(previous?.s("period") ?: scope.period)
    val location=mutableStateOf(old.s("location"))
    val spec=mutableStateOf(old.s("spec"))
    val category=mutableStateOf(old.s("category"))
    val rating=mutableStateOf(old.s("rating"))
    val note=mutableStateOf(old.s("note"))
    val action=mutableStateOf(old.s("action"))
    val comment=mutableStateOf(old.s("comment"))
    val keep=mutableStateOf(true)

    fun belongs(person:J,current:MealScope,item:J?,row:J?):Boolean =
        owner.isNotBlank() && person.s("uid")==owner && person.opt("revision")==base &&
            current==scope && meal==row?.id().orEmpty() && offer?.id()==item?.id() &&
            offer?.opt("revision")==item?.opt("revision") && offer?.money()==item?.money()

    fun restore(data:Snapshot):Target?{
        val row=if(meal.isBlank())null else data.me.rows("meals").singleOrNull{it.id()==meal} ?: return null
        val item=if(offer==null)null else data.rank.rows().firstOrNull{it.id()==offer.id()}
            ?: data.checkedChoice ?: return null
        if(!belongs(data.me,data.scope,item,row))return null
        if(item!=null && (item.s("status")!="供应" || item.s("supplyState")!="verified" ||
                item.optLong("expiresAt")<=data.cfg.optLong("server_time")))return null
        return when{
            row!=null -> Target(Route.Records,id=meal)
            item!=null -> Target(Route.Eat,item)
            else -> Target(Route.Manual)
        }
    }
}
