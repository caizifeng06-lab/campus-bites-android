package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import org.json.JSONObject
import java.net.URI
import java.net.URLEncoder
import java.time.LocalDate
import java.time.ZoneId
import java.time.Instant
import java.time.format.DateTimeFormatter
import java.util.UUID

internal val campusZone=ZoneId.of("Asia/Shanghai")
internal fun campusDay():LocalDate=LocalDate.now(campusZone)

@Serializable
internal data class ServingKey(val campus:String,val day:String,val period:String) {
    fun path():String {
        fun escaped(value:String)=URLEncoder.encode(value,"UTF-8")
        return "catalog?campus="+escaped(campus)+"&day="+day+"&period="+escaped(period)
    }
}

@Serializable
internal data class Serving(
    val version:Long,val campus:String,val day:String,val period:String,val items:List<Offer>
) {
    val key get()=ServingKey(campus,day,period)

    fun validate(expected:ServingKey):Serving {
        require(key==expected && version>=0 && items.size in 1..5000)
        require(items.map { it.id }.toSet().size==items.size)
        for(row in items) {
            require(row.campus==campus && row.kind=="校内" && row.art == -1)
            require(UUID.fromString(row.id).toString()==row.id && row.name.isNotBlank() && row.place.isNotBlank())
            require(row.revision>=0 && (row.price==null || row.price in 0.0..10000.0))
            if(row.url.isNotEmpty()) {
                val uri=URI(row.url)
                require(uri.scheme=="https" && !uri.host.isNullOrBlank() && uri.userInfo==null)
            }
            if(row.status=="供应") {
                require(row.checked==day && row.period==period && row.verifiedAt>0)
                require(Instant.ofEpochSecond(row.verifiedAt).atZone(campusZone).toLocalDate().toString()==day)
                require(allergens.containsAll(row.knownFree) && flavors.containsAll(row.tags))
            }
        }
        return this
    }
    fun merged(base:List<Offer>):List<Offer> =
        base.filterNot { it.kind=="校内" && it.campus==campus }+items
}

internal suspend fun fetchServing(key:ServingKey):Serving =
    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
        codec.decodeFromString<Serving>(getPublicPage(key.path())).validate(key)
    }

internal fun Offer.verification():String {
    val stamp=if(verifiedAt>0) Instant.ofEpochSecond(verifiedAt).atZone(campusZone)
        .format(DateTimeFormatter.ofPattern("MM-dd HH:mm")) else checked
    return listOf(stamp,period,status).filter { it.isNotBlank() }.joinToString(" · ")
}

@Serializable
private data class Applications(val items:List<Change>)

internal object CampusReview {
    suspend fun list(auth:SyncSession):List<Change> =
        codec.decodeFromString<Applications>(SyncClient.request("changes","GET",auth).toString()).items

    suspend fun propose(auth:SyncSession,c:Change):Change {
        val body=JSONObject(codec.encodeToString(c))
        return codec.decodeFromString(SyncClient.request("changes","POST",auth,body).toString())
    }

    suspend fun review(auth:SyncSession,c:Change,ok:Boolean,reason:String):Change {
        require(UUID.fromString(c.id).toString()==c.id)
        val body=JSONObject().put("ok",ok).put("reason",reason.trim())
        return codec.decodeFromString(SyncClient.request("changes/"+c.id+"/review","POST",auth,body).toString())
    }
}

internal class ReviewActions(private val s:AppState,private val scope:kotlinx.coroutines.CoroutineScope) {
    var busy by mutableStateOf(false)
        private set
    var notice by mutableStateOf("")
        private set
    fun run(action:suspend (SyncSession)->Unit) {
        if(busy) return
        val auth=SyncClient.session
        if(auth==null || auth.user!=s.currentUser) {
            s.modal="账号与同步"
            return
        }
        busy=true
        notice=""
        scope.launch {
            try {
                action(auth)
            } catch(cancelled:CancellationException) {
                throw cancelled
            } catch(e:Exception) {
                if(SyncClient.session!==auth) return@launch
                notice=when((e as? SyncError)?.code) {
                    "session_expired" -> {
                        if(SyncClient.expire(s,auth)) s.modal="账号与同步"
                        "请重新登录"
                    }
                    "forbidden" -> "当前账号无权审核该校区。"
                    "already_reviewed" -> "这条申请已处理，请刷新申请列表。"
                    "ambiguous_window" -> "窗口范围不明确，请改为逐菜核实。"
                    "bad_change","bad_price" -> "请检查价格、证据和窗口信息。"
                    "window_closed" -> "该窗口暂停或关闭，复业后再核实。"
                    "duplicate_offer" -> "该窗口已有相同菜品，请在详情页纠错。"
                    "stale_day","changed" -> "目录或日期已变化，请刷新后重新核对。"
                    "rate_limited" -> "请求较多，请稍后重试。"
                    else -> "未收到审核服务确认。请检查服务或刷新申请列表，勿重复提交。"
                }
            } finally { busy=false }
        }
    }
}

@Composable internal fun rememberReviewActions(s:AppState):ReviewActions {
    val scope=rememberCoroutineScope()
    return remember(s.currentUser) { ReviewActions(s,scope) }
}

@Composable internal fun ServingStatus(s:AppState) {
    if(s.filters.demo) return
    val cloud=s.published
    val status=when {
        s.updatingServing -> "正在核对当餐供应…"
        cloud!=null -> "云端第 "+cloud.version+" 版 · "+cloud.items.count { it.status=="供应" }+" 道已核实"
        s.cloudMode -> "未取得当餐目录，暂不推荐"
        else -> "本机核实 · 仅此设备可见"
    }
    Row(verticalAlignment=androidx.compose.ui.Alignment.CenterVertically) {
        Label(status,12,Grey,modifier=Modifier.weight(1f))
        if(s.cloudMode) Chip("用本机"){s.useLocalServing()}
        Space(6)
        if(!s.updatingServing) Chip(when { !s.cloudMode -> "读取云端"; cloud==null -> "重试"; else -> "刷新" }){s.refreshServing()}
    }
    if(!s.updatingServing && s.cloudMode && cloud==null) {
        Label("当餐服务尚未发布或网络不可用。可查看公开资料，或切回本机核实记录。",11,Grey)
    }
}
