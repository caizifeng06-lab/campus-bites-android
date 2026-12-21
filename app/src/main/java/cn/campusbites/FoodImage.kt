package cn.campusbites

import android.content.res.Resources
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.RamenDining
import androidx.compose.material.icons.outlined.RiceBowl
import androidx.compose.material.icons.outlined.LocalCafe
import androidx.compose.material.icons.outlined.Restaurant
import androidx.compose.material3.Icon
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp

internal data class Credit(val res:Int,val author:String,val source:String,val license:String,val terms:String)
internal data class PhotoKey(val kind:String,val campus:String,val place:String,val stall:String,val name:String,val spec:String)
internal sealed interface Visual {
    data class Reference(val credit:Credit):Visual
    data class Illustration(val tile:Int):Visual
}

// Only reviewed seed combinations may use bundled photos. Neither art nor a remote URL selects an image.
internal fun Offer.visual():Visual? {
    if (demo) {
        val sample=demoMenu.firstOrNull { it.id==id && it.name==name && it.window==window && it.spec==spec }
        return sample?.let { Visual.Illustration(it.art) }
    }
    if (url.isBlank()) return null
    return photoCatalog[PhotoKey(kind,campus,place,stall,name,spec)]
}

private val bitmaps=object:LruCache<Visual,Bitmap>(12*1024*1024) {
    override fun sizeOf(key:Visual,value:Bitmap)=value.allocationByteCount
}
private val sheets=LruCache<Int,Bitmap>(2)

internal fun loadPhoto(res:Resources,visual:Visual?):Bitmap? {
    if(visual==null) return null
    bitmaps.get(visual)?.let { return it }
    val result=try {
        when(visual) {
            is Visual.Reference -> BitmapFactory.decodeResource(res,visual.credit.res)
            is Visual.Illustration -> {
                val tile=visual.tile
                if(tile !in 0..33) return null
                val sheet=when { tile>=18 -> R.drawable.food_extra
                    tile>=9 -> R.drawable.food_more
                    else -> R.drawable.food_sheet }
                val b=sheets.get(sheet) ?: BitmapFactory.decodeResource(res,sheet)?.also { sheets.put(sheet,it) } ?: return null
                val count=if(tile>=18)4 else 3
                val index=when { tile>=18 -> tile-18
                    tile>=9 -> tile-9
                    else -> tile }
                val w=b.width/count
                val h=b.height/count
                Bitmap.createBitmap(b,index%count*w+3,index/count*h+3,w-6,h-6)
            }
        }
    } catch (_:Resources.NotFoundException) { null }
      catch (_:IllegalArgumentException) { null }
    if(result!=null) bitmaps.put(visual,result)
    return result
}

@Composable fun FoodImage(o:Offer,modifier:Modifier=Modifier,r:Int=10) {
    val res=LocalContext.current.resources
    val visual=o.visual()
    val bitmap=remember(res,visual) { loadPhoto(res,visual)?.asImageBitmap() }
    Box(modifier.clip(RoundedCornerShape(r.dp)),contentAlignment=Alignment.Center) {
        if(bitmap!=null) {
            val hint=if(visual is Visual.Reference)"同款参考" else "AI 示意"
            Image(bitmap,o.name+" · "+hint,Modifier.matchParentSize(),contentScale=ContentScale.Crop)
            Label(hint,10,White,modifier=Modifier.align(Alignment.BottomStart).padding(5.dp)
                .background(Ink.copy(alpha=.66f),RoundedCornerShape(5.dp)).padding(horizontal=5.dp,vertical=1.dp),max=1)
        } else {
            val (icon,bg,fg)=when(o.category) {
                "面食" -> Triple(Icons.Outlined.RamenDining,Color(0xffFFF2DF),Color(0xff896441))
                "饭类" -> Triple(Icons.Outlined.RiceBowl,Mint,Jade)
                "饮品","小吃" -> Triple(Icons.Outlined.LocalCafe,Color(0xffF8EDE8),Color(0xff875B4C))
                else -> Triple(Icons.Outlined.Restaurant,Color(0xffEDF2F2),Color(0xff506969))
            }
            Box(Modifier.matchParentSize().background(Brush.linearGradient(listOf(bg,bg.copy(alpha=.53f)))))
            Column(horizontalAlignment=Alignment.CenterHorizontally) {
                Icon(icon,null,Modifier.size(22.dp),tint=fg)
                Label("暂无照片",10,fg,max=1)
            }
        }
    }
}
