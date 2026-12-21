package cn.campusbites

import android.app.Application
import android.content.Context
import androidx.compose.runtime.*
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import java.time.LocalDate

class AppState(application: Application): AndroidViewModel(application), SyncBridge {
    private val local=application.getSharedPreferences("capsule-v2", Context.MODE_PRIVATE)
    override var currentUser:String? by mutableStateOf(null)
        private set
    override var isMaintainer by mutableStateOf(false)
        private set
    private val key get()="me:"+(currentUser ?: "@guest")
    private fun readPersonal()=local.getString(key,null)?.let { codec.decodeFromString<Personal>(it) } ?: Personal()
    var me by mutableStateOf(readPersonal())
        private set
    var directory by mutableStateOf(local.getString("directory",null)?.let{ codec.decodeFromString<Directory>(it) } ?: Directory())
        private set
    var base by mutableStateOf(demoMenu)
        private set
    val menu by derivedStateOf { directory.entries(base) }
    var loading by mutableStateOf(true)
    var tab by mutableIntStateOf(0)
    var modal by mutableStateOf("")
    var active by mutableStateOf<Offer?>(null)
    var edit by mutableStateOf<Meal?>(null)
    var comparison by mutableStateOf("")
    var day by mutableStateOf(LocalDate.now())
    private var undoHistory=false
    var previous by mutableStateOf<Personal?>(null)
    var banner by mutableStateOf("")
    private fun defaults():Filters {
        val profile=me.profile
        return Filters(campus=profile.campus,place=profile.place,budget=profile.budget?:15,demo=profile.place.isEmpty())
    }
    var filters by mutableStateOf(defaults())
        private set
    val ranking by derivedStateOf { rank(menu,filters,me,day) }
    private val publicMenus=RemoteMenu(application.filesDir)
    var menuUpdated by mutableLongStateOf(0L)
        private set
    var refreshing by mutableStateOf(false)
        private set
    var refreshFailed by mutableStateOf(false)
        private set
    var fromCache by mutableStateOf(false)
        private set

    fun refreshMenu() {
        if(loading || refreshing) return
        refreshing=true
        viewModelScope.launch {
            try {
                val snapshot=withContext(Dispatchers.IO) { publicMenus.refresh() }
                base=demoMenu+snapshot.items
                menuUpdated=snapshot.updatedAt
                fromCache=false
                refreshFailed=false
                checkChoice()
            } catch (cancelled:kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (_:Exception) {
                refreshFailed=true
            } finally {
                refreshing=false
            }
        }
    }

    init {
        viewModelScope.launch {
            val snapshot=withContext(Dispatchers.IO) {
                publicMenus.cached() ?: MenuSnapshot("bundled",0L,
                    listOf("szu.json" to "校内","nearby.json" to "周边").flatMap { (name,kind)->
                        application.assets.open(name).bufferedReader().use { decodeMenu(it.readText(),kind) }
                    })
            }
            menuUpdated=snapshot.updatedAt
            fromCache=menuUpdated!=0L
            base=demoMenu+snapshot.items
            checkChoice()
            loading=false
        }
    }
    fun rememberHistory() {
        val r=ranking.top.map { it.item.id }
        if (r.isEmpty()) return
        val row=History(day.toString(),filters.period,r,filters.chosen)
        if (me.history.firstOrNull()!=row) save(me.copy(history=(listOf(row)+me.history).take(60)),false)
    }
    fun set(f:Filters) {
        filters=f.copy(chosen="",preferred="",seen=emptySet())
    }
    fun reset() { filters=defaults() }
    fun refreshDay() {
        if (day!=LocalDate.now()) {day=LocalDate.now();reset()}
    }
    fun skip(id:String) {
        filters=filters.copy(skipped=filters.skipped+id,chosen="",preferred="")
        if(ranking.results.isEmpty() && filters.seen.isNotEmpty())filters=filters.copy(seen=emptySet())
    }
    fun undoSkip() {
        filters=filters.copy(preferred=filters.skipped.lastOrNull().orEmpty(),skipped=filters.skipped.dropLast(1),
            chosen="",seen=emptySet())
    }
    fun next() {
        val candidates=ranking.top.map{it.item.id}
        if (ranking.results.size<=3) { banner="这一轮已经看完了"; return }
        filters=filters.copy(seen=filters.seen+candidates,preferred="",chosen="")
    }
    fun confirmMeal(o:Offer) {
        if (o.id==filters.chosen && o==ranking.results.firstOrNull()?.item) record(o)
        else checkChoice()
    }
    private fun checkChoice() {
        if (filters.chosen.isNotEmpty() && ranking.results.firstOrNull()?.item?.id!=filters.chosen) {
            filters=filters.copy(chosen="",preferred="")
            banner="已选菜不再符合条件，请重新选择"
        }
    }
    fun feature(id:String,choose:Boolean=false) {
        if (ranking.results.none { it.item.id==id }) return
        filters=filters.copy(preferred=id,chosen=if(choose) id else "")
    }
    fun detail(o:Offer) { active=o; modal="详情" }
    fun record(o:Offer?,old:Meal?=null) { active=o;edit=old;modal="记一餐" }
    fun save(data:Personal,undoable:Boolean=true) {
        if(undoable) {
            previous=me
            undoHistory=data.history!=me.history
        }
        me=data
        checkChoice()
        local.edit().putString(key,codec.encodeToString(data)).apply()
    }
    fun update(data:Personal,msg:String) {
        banner=msg
        save(data)
    }
    fun undo() {
        val before=previous ?: return
        previous=null
        banner=""
        val profileChanged=me.profile!=before.profile
        save(if(undoHistory) before else before.copy(history=me.history),false)
        if (profileChanged) reset()
    }
    fun star(o:Offer) {
        val now=o.id.toggledIn(me.favorites)
        update(me.copy(favorites=now), if(o.id in now)"已收藏" else "已取消收藏")
    }
    fun publish(d:Directory) {
        directory=d
        checkChoice()
        local.edit().putString("directory",codec.encodeToString(d)).apply()
    }
    override fun exportPrivate()=codec.encodeToString(me)
    override fun importPrivate(json:String):Boolean=runCatching {
        val data=codec.decodeFromString<Personal>(json)
        require(data.valid() && json.contains("\"version\"") && json.contains("\"profile\""))
        previous=null;save(data,false);reset();true
    }.getOrDefault(false)
    override fun switchAccount(user:String?,maintainer:Boolean) {
        currentUser=user;isMaintainer=user!=null && maintainer
        me=readPersonal()
        previous=null;active=null;edit=null;comparison="";banner="";reset()
    }
    override fun clearPrivate() {
        previous=null;active=null;edit=null;comparison="";banner=""
        me=Personal();local.edit().remove(key).apply();reset()
    }
}
