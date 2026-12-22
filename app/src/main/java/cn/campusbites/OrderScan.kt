package cn.campusbites

import android.content.ActivityNotFoundException
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CropFree
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import androidx.exifinterface.media.ExifInterface
import java.io.ByteArrayOutputStream
import java.math.BigDecimal
import java.time.LocalDate
import java.util.Base64
import kotlin.math.roundToInt
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

internal fun orderAmount(s:String):Int? =
    if (Regex("[0-9]{1,5}(\\.[0-9]{1,2})?").matches(s))
        BigDecimal(s).movePointRight(2).intValueExact().takeIf{it<=1_000_000}
    else null

internal fun orderDay(day:String,today:String) = day.isEmpty() ||
    runCatching{LocalDate.parse(day)<=LocalDate.parse(today)}.getOrDefault(false)

internal data class OrderLine(
    val key:String, val name:String, val shop:String, val day:String, val period:String,
    val amount:String, val hint:String="", val duplicate:Boolean=false,
    val similar:Boolean=false, val allowSimilar:Boolean=false, val omitted:Boolean=false
){
    fun fields(today:String):J?{
        if(name.isBlank() && shop.isBlank() || !orderDay(day,today) ||
            amount.isNotEmpty() && orderAmount(amount)==null || similar && !allowSimilar)return null
        return obj("name" to name.trim(),"location" to shop.trim(),"period" to period,"day" to day,
            "priceCents" to orderAmount(amount),"sourceKey" to key,"allowSimilar" to allowSimilar)
    }
    val included get()=!omitted && !duplicate
}

internal fun orderLines(reply:J,periods:List<String>):List<OrderLine>{
    require(reply.opt("version")==1 && reply.s("kind")=="order_import" && reply.s("platform")=="meituan")
    val rows=reply.rows()
    require(rows.size in 1..12 && rows.distinctBy{it.s("sourceKey")}.size==rows.size)
    return rows.map { r->
        require(Regex("[0-9a-f]{64}").matches(r.s("sourceKey")) &&
            r.opt("duplicate") is Boolean && r.opt("similar") is Boolean &&
            r.opt("name") is String && r.opt("location") is String &&
            r.s("name").length<=100 && r.s("location").length<=100 && r.has("priceCents") &&
            (r.isNull("priceCents") || r.opt("priceCents") is Int && r.i("priceCents") in 0..1_000_000))
        OrderLine(r.s("sourceKey"),r.s("name"),r.s("location"),r.s("day"),
            r.s("period").takeIf { it in periods }.orEmpty(),
            if(r.isNull("priceCents"))"" else r.money().removePrefix("¥"),r.s("hint").take(90),
            r.getBoolean("duplicate"),r.getBoolean("similar"))
    }
}

internal fun orderBatch(rows:List<OrderLine>,today:String):J?{
    val items=rows.filter{it.included}.map{it.fields(today)?:return null}
    if(items.isEmpty())return null
    return obj("kind" to "order_import","platform" to "meituan","version" to 1,
        "confirmed" to true,"items" to items)
}

// Decode the chosen document only in memory. Never keep a URI grant or forward EXIF metadata.
private fun screenBitmap(bytes:ByteArray):Bitmap{
    val info=BitmapFactory.Options().apply{inJustDecodeBounds=true}
    BitmapFactory.decodeByteArray(bytes,0,bytes.size,info)
    require(info.outWidth in 160..16384 && info.outHeight in 160..16384)
    info.inJustDecodeBounds=false
    info.inSampleSize=1
    while(maxOf(info.outWidth,info.outHeight)/info.inSampleSize>4096 ||
        info.outHeight.toLong()*info.outWidth/info.inSampleSize/info.inSampleSize>8_000_000)
        info.inSampleSize*=2
    val bitmap=requireNotNull(BitmapFactory.decodeByteArray(bytes,0,bytes.size,info))
    val rotation=runCatching{ExifInterface(bytes.inputStream()).rotationDegrees}.getOrDefault(0)
    return if(rotation==0)bitmap else Bitmap.createBitmap(bitmap,0,0,bitmap.width,bitmap.height,
        Matrix().apply{postRotate(rotation.toFloat())},true)
}

internal fun orderCrop(image:Bitmap,top:Float,bottom:Float):Bitmap{
    val start=(top*image.height).roundToInt()
    val end=(bottom*image.height).roundToInt()
    return Bitmap.createBitmap(image,0,start,image.width,end-start)
}

internal fun orderScanBody(image:Bitmap,consent:Boolean):J?{
    if(!consent || minOf(image.width,image.height)<160)return null
    for(quality in listOf(92,80,65)){
        val jpeg=ByteArrayOutputStream().use {
            require(image.compress(Bitmap.CompressFormat.JPEG,quality,it))
            it.toByteArray()
        }
        if(jpeg.size<=1_400_000)return obj("version" to 1,"platform" to "meituan","kind" to "order_import",
            "consent" to true,"jpeg" to Base64.getEncoder().encodeToString(jpeg))
    }
    return null
}

@Composable
internal fun ScanOrders(b:Bites,label:String?=null,manual:()->Unit){
    val resolver=LocalContext.current.contentResolver
    val scope=rememberCoroutineScope()
    val uid=b.me.s("uid")
    var image by remember(uid){mutableStateOf<Bitmap?>(null)}
    var preparing by remember(uid){mutableStateOf(false)}
    var notice by remember(uid){mutableStateOf("")}
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()){uri->
        if(uri==null)return@rememberLauncherForActivityResult
        notice=""
        preparing=true
        scope.launch {
            try{
                val pixels=withContext(Dispatchers.IO){
                    require(uri.scheme=="content")
                    val raw=requireNotNull(resolver.openInputStream(uri)).use{CloudApi.readBytes(it,-1,16*1024*1024)}
                    screenBitmap(raw)
                }
                if(uid==b.me.s("uid"))image=pixels
            }catch(e:CancellationException){throw e}
            catch(_:Exception){notice="无法读取这张图，请选 16 MB 以内的订单列表截图，或手录订单。"}
            finally{preparing=false}
        }
    }
    val choose:()->Unit={
        try{picker.launch("image/*")}
        catch(_:ActivityNotFoundException){notice="无法打开相册，请手录订单。"}
    }
    val text=if(preparing)"读取图片中…" else label?:"识别美团订单"
    if(label==null)Secondary(text,enabled=!b.busy && !preparing,action=choose)
    else JournalAction(text,Icons.Outlined.CropFree,!b.busy && !preparing,action=choose)
    if(notice.isNotBlank())OrderCaption(notice)
    image?.let { bitmap->
        ScanDialog(b,bitmap,{image=null},{image=null;manual()})
    }
}

@Composable
private fun ScanDialog(b:Bites,image:Bitmap,close:()->Unit,manual:()->Unit){
    val scope=rememberCoroutineScope()
    var top by remember{mutableFloatStateOf(.14f)}
    var bottom by remember{mutableFloatStateOf(.91f)}
    var loading by remember{mutableStateOf(false)}
    var issue by remember{mutableStateOf("")}
    var rows by remember{mutableStateOf(emptyList<OrderLine>())}
    val periods=b.cfg.strings("periods")
    val scroll=rememberScrollState()
    val batch=orderBatch(rows,b.f.day)
    val count=rows.count{it.included}
    Dialog(onDismissRequest={if(!b.busy)close()},properties=DialogProperties(
        usePlatformDefaultWidth=false,
        securePolicy=if(BuildConfig.DEBUG)SecureFlagPolicy.Inherit else SecureFlagPolicy.SecureOn
    )){
        Surface(Modifier.fillMaxWidth().padding(12.dp).imePadding(),shape=MaterialTheme.shapes.large){
            Column(Modifier.fillMaxWidth().padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
                Text(if(rows.isEmpty())"裁剪美团订单" else "核对 "+rows.size+" 笔订单",style=MaterialTheme.typography.titleLarge)
                Column(Modifier.fillMaxWidth().weight(1f,fill=false).verticalScroll(scroll),
                    verticalArrangement=Arrangement.spacedBy(8.dp)){
                    if(rows.isEmpty()){
                        OrderCaption("仅发送下方范围给食间识别，不保存图片。裁掉姓名、地址、电话和订单号，保留店名、金额和已完成标记。")
                        val crop=remember(image,top,bottom){orderCrop(image,top,bottom)}
                        Image(crop.asImageBitmap(),"将要发送的订单截图",Modifier.fillMaxWidth().height(320.dp),contentScale=ContentScale.Fit)
                        OrderCaption("调整上边界")
                        Slider(top,{top=it},Modifier.semantics{contentDescription="上边界"},enabled=!loading,
                            valueRange=0f..(bottom-.15f).coerceAtLeast(.001f))
                        OrderCaption("调整下边界")
                        Slider(bottom,{bottom=it},Modifier.semantics{contentDescription="下边界"},enabled=!loading,
                            valueRange=(top+.15f).coerceAtMost(.999f)..1f)
                        if(issue.isNotBlank())Text(issue,color=MaterialTheme.colorScheme.error)
                    }else{
                        OrderCaption("只记下单，不计入就餐或喜欢。请核对金额与商品，没显示的日期和餐次可留空。")
                        rows.forEachIndexed { index,line->
                            key(line.key){
                                OrderReviewLine(index+1,line,periods,b.f.day){updated->
                                    rows=rows.toMutableList().apply{set(index,updated)}
                                }
                            }
                        }
                    }
                }
                if(rows.isEmpty()){
                    Primary(if(loading)"正在识别…" else "同意识别",Modifier.fillMaxWidth(),enabled=!loading){
                        if(loading)return@Primary
                        loading=true
                        issue=""
                        scope.launch {
                            try{
                                val req=withContext(Dispatchers.Default){orderScanBody(orderCrop(image,top,bottom),true)}
                                if(req==null){issue="图片太大或裁剪范围太小，请调整范围。";return@launch}
                                val response=b.background("/v2/order-import",req)?:return@launch
                                rows=orderLines(response,periods)
                                scroll.scrollTo(0)
                            }catch(e:CancellationException){throw e}
                            catch(e:CloudError){
                                issue=when(e.status){
                                    400,422->"没读到已完成的美团订单，请调整范围或换一张订单列表截图。"
                                    429,503->"识别服务正忙，请稍后重试或手录订单。"
                                    else->"这次没有读完，请重试或手录订单。"
                                }
                            }catch(_:Exception){issue="图片内容不清楚，请换一张图或手录订单。"}
                            finally{loading=false}
                        }
                    }
                }else if(count>0){
                    if(batch==null)OrderCaption("请修正标记的字段或核对可能重复的订单。")
                    Primary("确认导入 $count 笔",Modifier.fillMaxWidth(),enabled=batch!=null && !b.busy){
                        if(batch!=null)b.save("orders",batch,"已导入 $count 笔美团订单",Route.Report)
                    }
                }else OrderCaption("没有新增订单。已导入的订单保留原记录。")
                if(b.error.isNotBlank())OrderCaption(b.error)
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                    TextButton(close,enabled=!b.busy){Text(if(rows.isEmpty())"取消" else "放弃草稿")}
                    TextButton(manual,enabled=!b.busy){Text("改为手录")}
                }
            }
        }
    }
}

@Composable
private fun OrderReviewLine(index:Int,line:OrderLine,periods:List<String>,today:String,update:(OrderLine)->Unit){
    var editing by remember{mutableStateOf(false)}
    HorizontalDivider()
    val total=line.amount.takeIf{it.isNotEmpty()}?.let{"¥$it"}?:"金额待补"
    Text("$index. "+line.shop.ifBlank{"店名待补"}+" · "+total,style=MaterialTheme.typography.titleMedium)
    if(line.duplicate){
        OrderCaption("这笔已导入，将与原记录合并，不重复计数。")
        return
    }
    if(!line.omitted){
        OrderCaption(listOf(line.name.ifBlank{"商品名待补"},line.day.ifBlank{"日期不明"},line.period.ifBlank{"餐次不明"}).joinToString(" · "))
        if(line.hint.isNotEmpty())OrderCaption("截图只显示部分文字，请核对 "+line.hint)
        if(line.similar){
            OrderCaption("同一家店有金额相同的订单。若是同一笔，请移除此行。")
            ChoicePill("确认是另一笔",line.allowSimilar){update(line.copy(allowSimilar=!line.allowSimilar))}
        }
        if(editing){
            OutlinedTextField(line.shop,{update(line.copy(shop=it.take(100)))},singleLine=true,label={Text("店名")},
                isError=line.shop.isBlank() && line.name.isBlank())
            OutlinedTextField(line.name,{update(line.copy(name=it.take(100)))},singleLine=true,label={Text("菜名")})
            OutlinedTextField(line.amount,{update(line.copy(amount=it.take(8)))},singleLine=true,label={Text("实付金额（元）")},
                isError=line.amount.isNotEmpty() && orderAmount(line.amount)==null)
            OutlinedTextField(line.day,{update(line.copy(day=it.take(10)))},singleLine=true,label={Text("日期 YYYY-MM-DD")},
                isError=!orderDay(line.day,today))
            ChoiceGroup{
                periods.forEach{p->ChoicePill(p,p==line.period){update(line.copy(period=if(line.period==p)"" else p))}}
            }
        }
    }
    Row {
        if(!line.omitted)TextButton({editing=!editing}){Text(if(editing)"收起修改" else "修改")}
        TextButton({update(line.copy(omitted=!line.omitted))}){Text(if(line.omitted)"恢复这笔" else "移除这笔")}
    }
}

@Composable
private fun OrderCaption(text:String)=Text(text,style=MaterialTheme.typography.bodySmall,color=Muted)
