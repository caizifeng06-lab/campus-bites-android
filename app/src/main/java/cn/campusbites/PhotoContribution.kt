package cn.campusbites

import android.content.ActivityNotFoundException
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import androidx.exifinterface.media.ExifInterface
import androidx.core.graphics.scale
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset
import java.util.Base64
import java.util.UUID
import kotlin.math.roundToInt
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private const val REQUESTS="/v2/media-changes"
private const val MAX_BYTES=1024*1024
private val localZone=ZoneOffset.ofHours(8)
internal class CleanPhoto(val jpeg:ByteArray,val thumb:ByteArray?)

private fun Bitmap.shrink(edge:Int):Bitmap {
    val ratio=edge.toDouble()/maxOf(width,height)
    return if(ratio>=1) this else scale(
        (width*ratio).roundToInt().coerceAtLeast(1),(height*ratio).roundToInt().coerceAtLeast(1),true)
}

private fun Bitmap.encoded(quality:Int)=ByteArrayOutputStream().use {
    require(compress(Bitmap.CompressFormat.JPEG,quality,it))
    it.toByteArray()
}

// Only the re-encoded pixels leave this function. Neither the URI nor EXIF is retained.
internal fun cleanPhoto(bytes:ByteArray):CleanPhoto {
    val options=BitmapFactory.Options().apply{inJustDecodeBounds=true}
    BitmapFactory.decodeByteArray(bytes,0,bytes.size,options)
    val edge=maxOf(options.outWidth,options.outHeight)
    require(edge<=16384 && minOf(options.outWidth,options.outHeight)>0)
    options.inJustDecodeBounds=false
    while(edge/options.inSampleSize.coerceAtLeast(1)>2880) options.inSampleSize=options.inSampleSize.coerceAtLeast(1)*2
    val raw=requireNotNull(BitmapFactory.decodeByteArray(bytes,0,bytes.size,options)).shrink(1440)
    val orientation=runCatching{ ExifInterface(bytes.inputStream()).getAttributeInt(ExifInterface.TAG_ORIENTATION,1) }
        .getOrDefault(1)
    val matrix=Matrix().apply {
        if(orientation in listOf(2,4,5,7)) postScale(-1f,1f)
        postRotate(when(orientation){3,4->180f;6,7->90f;5,8->-90f;else->0f})
    }
    val image=Bitmap.createBitmap(raw,0,0,raw.width,raw.height,matrix,true)
    val thumb=image.shrink(360).takeIf{it.width<image.width && it.height<image.height}?.encoded(78)
    for(quality in listOf(90,82,72,60,45)){
        val jpeg=image.encoded(quality)
        if(jpeg.size+(thumb?.size?:0)<=MAX_BYTES)return CleanPhoto(jpeg,thumb)
    }
    error("photo_too_large")
}

internal fun photoRequest(
    id:String, item:J, version:Long, now:Long, reason:String, report:Boolean, image:CleanPhoto?,
    author:String, date:String, consent:Boolean
):J? {
    if(!validId(id) || !validId(item.id()) || item.optInt("revision",-1)<0 || version<0 ||
        reason.trim().length !in 1..160)return null
    val body=obj("id" to id,"offer" to item.id(),"base" to version,"revision" to item.i("revision"),
        "operation" to if(report)"report" else "submit","reason" to reason.trim())
    if(report){
        val media=item.o("media")
        if(media.has("status") && media.s("status")!="approved")return null
        if(!media.isNull("validUntil")){
            val end=media.opt("validUntil")
            if((end !is Int && end !is Long) || now<=0 || media.optLong("validUntil")<=now)return null
        }
        return body.takeIf{media.s("url").startsWith("/v2/media/"+item.id()+"/")}
    }
    if(!consent || author.trim().length !in 1..32 || author.any{it=='<' || it=='>'} || image==null || image.jpeg.isEmpty() ||
        image.jpeg.size+(image.thumb?.size?:0)>MAX_BYTES)return null
    val captured=runCatching{LocalDate.parse(date.trim()).atStartOfDay().toEpochSecond(localZone)}.getOrNull()
        ?:return null
    if(captured !in 1L..now)return null
    val encoder=Base64.getEncoder()
    val photo=obj("jpeg" to encoder.encodeToString(image.jpeg),"kind" to "本店实拍",
        "author" to author.trim(),"license" to "作者授权","consent" to true,
        "capturedAt" to captured,"validUntil" to now+365L*86400)
    image.thumb?.let{photo.put("variants",A().put(encoder.encodeToString(it)))}
    return body.put("photo",photo)
}

private fun authorized(me:J,campus:String)=me.s("role")=="maintainer" && campus in me.strings("scopes")

internal fun mayReviewPhoto(me:J,campus:String,row:J)=authorized(me,campus) &&
    row.s("campus")==campus && row.s("state")=="pending" && row.opt("mine")==false && row.optBoolean("canReview")

internal fun mayWithdrawPhoto(row:J)=row.optBoolean("mine") && (row.s("state")=="pending" ||
    row.s("state")=="approved" && row.s("operation")=="submit")

private fun stamp(seconds:Long)=runCatching{Instant.ofEpochSecond(seconds).atOffset(localZone)
    .toLocalDate().toString()}.getOrDefault("日期待核实")

private fun J.photoTarget()=listOf(s("name"),s("spec"),location()).filter{it.isNotBlank()}.joinToString(" · ")

@Composable
private fun Caption(label:String){
    Text(label,style=MaterialTheme.typography.bodySmall,color=Muted)
}

@Composable
private fun Preview(bitmap:Bitmap,label:String){
    Image(bitmap.asImageBitmap(),label,Modifier.fillMaxWidth().height(180.dp)
        .clip(RoundedCornerShape(12.dp)),contentScale=ContentScale.Fit)
}

@Composable
private fun PhotoInput(value:String,label:String,busy:Boolean,max:Int=160,update:(String)->Unit){
    OutlinedTextField(value,{update(it.take(max))},Modifier.fillMaxWidth(),enabled=!busy,
        singleLine=true,label={Text(label)},shape=RoundedCornerShape(12.dp))
}

@Composable
fun PhotoContribution(b:Bites,offer:J?=null){
    key(b.me.s("uid"),b.f.campus,offer?.id(),b.epoch){
        when{
            offer==null -> if(b.member) PhotoQueue(b) else Unit
            b.route==Route.Photo && b.member -> PhotoForm(b,offer)
            else -> TextButton({b.go(Route.Photo,offer)},enabled=!b.busy){
                val photo=offer.authorizedPhoto(photoTime(offer.optJSONObject("media")))
                Text(if(photo==null)"补充实拍" else "补充实拍或举报错图")
            }
        }
    }
}

@Composable
private fun PhotoForm(b:Bites,item:J){
    var report by remember{mutableStateOf(false)}
    var image by remember{mutableStateOf<CleanPhoto?>(null)}
    var reason by remember(report){mutableStateOf("")}
    var author by remember(report){mutableStateOf("")}
    var date by remember(report){mutableStateOf("")}
    var consent by remember(report){mutableStateOf(false)}
    var notice by remember{mutableStateOf("")}
    var confirm by remember{mutableStateOf(false)}
    var preparing by remember{mutableStateOf(false)}
    val resolver=LocalContext.current.contentResolver
    val scope=rememberCoroutineScope()
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()){uri->
        if(uri==null)return@rememberLauncherForActivityResult
        image=null
        consent=false
        notice=""
        preparing=true
        scope.launch {
            try{
                image=withContext(Dispatchers.IO){
                    require(uri.scheme=="content")
                    val bytes=requireNotNull(resolver.openInputStream(uri)).use{CloudApi.readBytes(it,-1,16*MAX_BYTES)}
                    cleanPhoto(bytes)
                }
            }catch(e:CancellationException){throw e}
            catch(_:Exception){notice="无法处理，请选一张 16 MB 以内的清晰菜品照片。"}
            finally{preparing=false}
        }
    }
    val busy=b.busy || preparing
    val version=b.cfg.optLong("media_version",-1)
    val grantTime=photoTime(item.optJSONObject("media"))
    val reportable=item.authorizedPhoto(grantTime)!=null
    val now=if(report)grantTime else b.cfg.optLong("server_time")
    if(report && !reportable){
        // Never convert a report into an upload or carry its text over to a different photo.
        LaunchedEffect(Unit){confirm=false}
        Text("当前图片已失效，无法继续举报。",style=MaterialTheme.typography.bodyMedium)
        Secondary("返回菜品",enabled=!busy){b.back()}
        return
    }
    val request=remember(report,image,reason,author,date,version,now,item){UUID.randomUUID().toString()}
    val body=remember(request,consent){
        photoRequest(request,item,version,now,reason,report,image,author,date,consent)
    }
    val agreement:(@Composable ()->Unit)?=if(report)null else {
        {
            Row(Modifier.fillMaxWidth().heightIn(min=48.dp).toggleable(consent,enabled=!busy && image!=null,
                role=Role.Checkbox,onValueChange={consent=it}),verticalAlignment=Alignment.CenterVertically){
                Checkbox(consent,null,enabled=!busy && image!=null)
                Text("我确认无私人信息，同意将照片与署名交给食间审核，通过后公开展示一年，可撤回。",
                    Modifier.padding(start=8.dp),style=MaterialTheme.typography.bodyMedium)
            }
        }
    }
    PhotoEditor(if(report)"核对举报" else "核对投稿",!busy && body!=null,!b.busy,{confirm=true},b::back,agreement){
        Text(if(report)"举报错图" else "补充实拍",style=MaterialTheme.typography.headlineMedium)
        Text(item.photoTarget(),style=MaterialTheme.typography.titleMedium)
        if(reportable){
            TextButton({report=!report;image=null;notice=""},enabled=!busy){
                Text(if(report)"改为补充实拍" else "举报当前照片")
            }
        }
        if(report){
            CloudPhoto(item.optJSONObject("media"),Modifier.fillMaxWidth().height(166.dp))
            Caption("写明不符的地方。举报只交给审核人员，不上传你选择的照片。")
        }else{
            Caption("只选自己拍摄的本店本菜。避开人脸、收据和联系方式，定位等附加信息会移除。")
            val preview=remember(image){image?.jpeg?.let{BitmapFactory.decodeByteArray(it,0,it.size)}}
            if(preview!=null) Preview(preview,"待投稿的菜品实拍")
            Secondary(if(preparing)"正在处理" else if(image==null)"选择照片" else "重新选图",enabled=!busy){
                try{picker.launch("image/*")}catch(_:ActivityNotFoundException){notice="此设备没有可用的图片选择器。"}
            }
            if(notice.isNotBlank()) Caption(notice)
            PhotoInput(author,"公开署名，可用昵称",busy,32){author=it}
            if(author.any{it=='<' || it=='>'}) Caption("署名不能含尖括号")
            PhotoInput(date,"拍摄日期 YYYY-MM-DD",busy,10){date=it}
            Caption("请填真实日期，不能晚于 "+stamp(now))
        }
        PhotoInput(reason,if(report)"举报理由" else "来源说明，例如午餐现场拍摄",busy){reason=it}
    }
    if(confirm && body!=null) AlertDialog(onDismissRequest={confirm=false},
        title={Text(if(report)"提交举报？" else "提交实拍审核？")},
        text={Text(item.photoTarget()+"\n"+reason.trim()+if(report)"" else "\n公开署名 "+author.trim()+" · 授权至 "+stamp(body.o("photo").optLong("validUntil")))},
        dismissButton={TextButton({confirm=false}){Text(if(report)"返回修改" else "暂不上传")}},
        confirmButton={TextButton({
            confirm=false
            b.fetch(REQUESTS,body){reply->
                if(reply.id()!=request || reply.s("offer")!=item.id())b.error="结果不明，请在「我的」核对进度"
                else{
                    b.back()
                    b.message="申请已提交，可在「我的」查看进度"
                }
            }
        },enabled=!busy){Text(if(report)"确认举报" else "确认上传")}})
}

@Composable
internal fun PhotoEditor(label:String,ready:Boolean,cancellable:Boolean,review:()->Unit,
                         cancel:()->Unit,agreement:(@Composable ()->Unit)?=null,
                         fields:@Composable ColumnScope.()->Unit){
    BoxWithConstraints(Modifier.fillMaxSize().imePadding()){
        // With very little height left above the keyboard, keep all controls in one scroll.
        // The text authorizing publication and the submit action share one surface.
        // Keep a usable form area above it or let both scroll with the form.
        val pinned=if(agreement==null) maxHeight>=240.dp else
            maxHeight>=420.dp && maxWidth>=320.dp && androidx.compose.ui.platform.LocalDensity.current.fontScale<=1.3f
        Column(Modifier.fillMaxSize()){
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(18.dp),
                verticalArrangement=Arrangement.spacedBy(10.dp)){
                fields()
                if(!pinned){
                    agreement?.invoke()
                    Primary(label,Modifier.fillMaxWidth(),ready,review)
                }
                TextButton(cancel,enabled=cancellable){Text("取消并返回")}
                Caption("可在「我的」查看进度。网络中断时先核对进度，再重试同一申请。")
            }
            if(pinned){
                if(agreement!=null)Box(Modifier.fillMaxWidth().padding(horizontal=18.dp)){agreement()}
                Primary(label,Modifier.fillMaxWidth().padding(horizontal=18.dp,vertical=8.dp),ready,review)
            }
        }
    }
}

internal fun J.photoDecisionNote()=if(s("state")=="withdrawn"){
    s("withdrawal").takeIf{it.isNotBlank()}?.let{"撤回理由 · $it"}?:"已停止展示"
}else s("explanation")

private fun J.photoState()=when(s("state")){
    "pending"->"待审核"
    "approved"->"已采纳"
    "rejected"->"已驳回"
    "withdrawn"->"已撤回"
    else->"请刷新核实"
}

@Composable
private fun PhotoQueue(b:Bites){
    val campus=b.f.campus
    val reviewer=authorized(b.me,campus)
    var open by remember{mutableStateOf(false)}
    var missing by remember{mutableStateOf(false)}
    var rows by remember{mutableStateOf<List<J>?>(null)}
    var detail by remember(CloudApi.generation){mutableStateOf<J?>(null)}
    fun load(gaps:Boolean){
        missing=gaps
        detail=null
        rows=null
        val url=if(gaps)"/v2/media-missing?"+query("campus" to campus) else REQUESTS
        b.fetch(url){list->
            rows=list.rows().filter{r->
                validId(r.id()) && if(gaps)reviewer && r.s("campus")==campus
                else r.optBoolean("mine") || mayReviewPhoto(b.me,campus,r)
            }
        }
    }
    TextButton({
        open=!open
        if(open)load(false) else {rows=null;detail=null}
    },enabled=!b.busy){Text(if(open)"收起照片申请" else if(reviewer)"照片申请与复核" else "照片申请")}
    if(!open)return
    Column(Modifier.fillMaxWidth().padding(horizontal=4.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
        Row{
            TextButton({load(false)},enabled=!b.busy){Text(if(missing)"返回申请" else "刷新申请")}
            if(reviewer)TextButton({load(true)},enabled=!b.busy){Text(if(missing)"刷新缺图" else "查看缺图")}
        }
        Caption(when{
            missing->campus+"校区 · 进入菜品详情核对规格后再补图"
            reviewer->"本人申请和"+campus+"校区内可复核的其他申请"
            else->"仅本人的实拍投稿和举报"
        })
        if(rows?.isEmpty()==true) Caption(if(missing)"当前校区暂无缺图" else "暂无照片申请")
        var limit by remember(rows){mutableIntStateOf(10)}
        rows.orEmpty().take(limit).forEach {r->
            key(r.id()){
                HorizontalDivider()
                Text(r.photoTarget(),style=MaterialTheme.typography.titleMedium)
                if(missing){
                    TextButton({b.link(Target(Route.Detail,id=r.id()))},enabled=!b.busy){Text("查看菜品")}
                }else{
                    val active=detail?.takeIf{it.id()==r.id()}
                    Caption(listOf(if(r.optBoolean("mine"))"我的" else "待我复核",
                        if(r.s("operation")=="submit")"补图" else "举报",r.photoState(),stamp(r.optLong("at"))).joinToString(" · "))
                    if(r.photoDecisionNote().isNotBlank()) Text(r.photoDecisionNote())
                    TextButton({
                        detail=null
                        if(active==null)b.fetch(REQUESTS+"/"+r.id()){reply->
                            if(reply.id()==r.id() && reply.s("offer")==r.s("offer") &&
                                (reply.optBoolean("mine") || mayReviewPhoto(b.me,campus,reply))) detail=reply
                            else b.error="申请状态已变化，请刷新申请"
                        }
                    },enabled=!b.busy){Text(if(active==null)"核对申请" else "收起详情")}
                    if(active!=null) PhotoDecision(b,active){reply->
                        detail=null
                        rows=rows.orEmpty().map{if(it.id()==reply.id())reply else it}
                            .filter{it.optBoolean("mine") || mayReviewPhoto(b.me,campus,it)}
                        b.message=reply.photoState()
                        if(reply.optLong("media_version")!=b.cfg.optLong("media_version"))b.refresh()
                    }
                }
            }
        }
        if(limit<rows.orEmpty().size)TextButton({limit+=10}){Text("查看更多")}
    }
}

// Review every uploaded representation, including the thumbnail shown by smaller screens.
internal fun reviewPhotos(photo:J):List<Bitmap> {
    val variants=photo.strings("variants")
    require(variants.size<=2)
    val width=photo.i("width")
    val height=photo.i("height")
    require(width in 1..2048 && height in 1..2048)
    var remaining=MAX_BYTES
    return (listOf(photo.s("jpeg"))+variants).mapIndexed{index,encoded->
        val bytes=Base64.getDecoder().decode(encoded)
        require(bytes.size in 1..remaining)
        remaining-=bytes.size
        val metadata=BitmapFactory.Options().apply{inJustDecodeBounds=true}
        BitmapFactory.decodeByteArray(bytes,0,bytes.size,metadata)
        val w=metadata.outWidth
        val h=metadata.outHeight
        require(metadata.outMimeType=="image/jpeg")
        if(index==0){
            val digest=MessageDigest.getInstance("SHA-256").digest(bytes).joinToString(""){"%02x".format(it)}
            require(digest==photo.s("sha256") && w==width && h==height)
        }else require(w in 1 until width && h in 1 until height &&
            kotlin.math.abs(w*height-h*width)<=maxOf(width,height))
        requireNotNull(BitmapFactory.decodeByteArray(bytes,0,bytes.size))
    }
}

private fun readReviewImages(row:J,epoch:Long,now:Long):List<Bitmap> {
    if(row.s("operation")=="report"){
        val ref=CloudApi.photoRef(row.optJSONObject("currentMedia"),now=now)?:return emptyList()
        if(!ref.url.startsWith("/v2/media/"+row.s("offer")+"/"))return emptyList()
        return listOfNotNull(CloudApi.image(ref,epoch))
    }
    return reviewPhotos(row.o("photo"))
}

@Composable
private fun PhotoDecision(b:Bites,row:J,done:(J)->Unit){
    val review=mayReviewPhoto(b.me,b.f.campus,row)
    val withdraw=mayWithdrawPhoto(row)
    val epoch=CloudApi.generation
    val report=row.s("operation")=="report"
    var reason by remember(row){mutableStateOf("")}
    var decision by remember(row,epoch){mutableStateOf("")}
    var pictures by remember(row,epoch){mutableStateOf(emptyList<Bitmap>())}
    var loading by remember(row,epoch){mutableStateOf(row.s("state")=="pending")}
    val pending=row.s("state")=="pending"
    Text(row.s("reason"),style=MaterialTheme.typography.bodyMedium)
    if(row.s("state")=="withdrawn" && row.s("explanation").isNotBlank())
        Caption("撤回前的审核意见 · "+row.s("explanation"))
    if(pending){
        val now=b.cfg.optLong("server_time")
        LaunchedEffect(row,epoch){
            val result=withContext(Dispatchers.IO){
                try{readReviewImages(row,epoch,now)}catch(_:Exception){emptyList()}
            }
            if(epoch==CloudApi.generation){pictures=result;loading=false}
        }
        if(!report){
            val photo=row.o("photo")
            Caption(photo.s("author")+" · "+photo.s("license")+" · 拍摄于 "+stamp(photo.optLong("capturedAt"))+
                " · 授权至 "+stamp(photo.optLong("validUntil")))
        }
        when{
            loading->Caption("正在读取核对图")
            pictures.isEmpty()->Caption("无法核对照片，请刷新后再试")
            else->pictures.forEachIndexed{index,bitmap->
                val label=if(report)"被举报的当前照片" else if(index==0)"待审原图" else "待审缩略图 $index"
                Caption(label+" · "+bitmap.width+" × "+bitmap.height)
                Preview(bitmap,label)
            }
        }
    }
    if(!review && !withdraw)return
    PhotoInput(reason,if(withdraw)"撤回理由" else "审核理由",b.busy){reason=it}
    val ready=!b.busy && reason.isNotBlank()
    if(withdraw) Secondary("撤回申请",enabled=ready){decision="撤回"}
    if(review){
        Primary(if(report)"采纳举报并下架" else "采纳并公开",enabled=ready && pictures.isNotEmpty()){decision="采纳"}
        Secondary("驳回申请",enabled=ready && pictures.isNotEmpty()){decision="驳回"}
    }
    if(decision.isNotEmpty()) AlertDialog(onDismissRequest={decision=""},
        title={Text("确认"+decision+"？")},
        text={Text(row.photoTarget()+"\n"+reason.trim())},
        dismissButton={TextButton({decision=""}){Text("取消")}},
        confirmButton={TextButton({
            val choice=decision
            decision=""
            val body=obj("reason" to reason.trim())
            if(review)body.put("ok",choice=="采纳")
            b.fetch(REQUESTS+"/"+row.id()+if(withdraw)"/withdraw" else "/review",body){reply->
                if(reply.id()==row.id() && reply.s("offer")==row.s("offer"))done(reply)
                else b.error="结果不明，请刷新核实"
            }
        },enabled=ready){Text("确认"+decision)}})
}
