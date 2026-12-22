@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ChevronRight
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale

private val StarGold=Color(0xFFEC9715)
private val StarTrack=Color(0xFFE8E3DC)
private val StarInk=Color(0xFF683D0C)
private val StarSurface=Color(0xFFFFF8E9)

// The service, not the visible page of reviews, controls what may be disclosed.
internal fun J.publishedAverage():Double? {
    if((opt("count") as? Int ?: 0)<5 || s("sample")=="样本少")return null
    val value=(opt("average") as? Number)?.toDouble()?.takeIf{it in 1.0..5.0} ?:return null
    return String.format(Locale.ROOT,"%.1f",value).toDouble()
}

internal fun J.publishedDistribution():List<Int>{
    if(publishedAverage()==null || s("sample")!="充足")return emptyList()
    val d=optJSONArray("distribution") ?:return emptyList()
    if(d.length()!=5)return emptyList()
    val numbers=(4 downTo 0).map{ d.opt(it) as? Int ?:return emptyList() }
    return if(numbers.all{it>=0} && numbers.sumOf{it.toLong()}==i("count").toLong())numbers else emptyList()
}

internal fun starFill(mean:Double,index:Int)=(mean-index).coerceIn(0.0,1.0).toFloat()

// The 24-unit star outline is shared by the read-only track and whole-star controls.
@Composable
private fun StarGlyph(fill:Float,diameter:Dp) {
    Canvas(Modifier.size(diameter)){
        val unit=size.minDimension/24f
        val path=Path().apply{
            moveTo(12*unit,1.6f*unit)
            lineTo(15.3f*unit,8.1f*unit)
            lineTo(22.6f*unit,9.2f*unit)
            lineTo(17.3f*unit,14.3f*unit)
            lineTo(18.6f*unit,21.6f*unit)
            lineTo(12*unit,18.2f*unit)
            lineTo(5.4f*unit,21.6f*unit)
            lineTo(6.7f*unit,14.3f*unit)
            lineTo(1.4f*unit,9.2f*unit)
            lineTo(8.7f*unit,8.1f*unit)
            close()
        }
        drawPath(path,StarTrack)
        if(fill>0)clipRect(right=size.width*fill){drawPath(path,StarGold)}
    }
}

@Composable
internal fun StarRow(average:Double,size:Dp=20.dp){
    if(average !in 1.0..5.0)return
    val label=if(average%1.0==0.0)average.toInt().toString() else average.toString()
    Row(Modifier.semantics{text=AnnotatedString("$label 星")}){
        repeat(5){StarGlyph(starFill(average,it),size)}
    }
}

internal fun starDescription(stars:Int)=when(stars){
    1->"很不满意"
    2->"不满意"
    3->"一般"
    4->"满意"
    5->"非常满意"
    else->"点亮星星，选个分数"
}

@Composable
internal fun StarInput(stars:Int,enabled:Boolean,onSelect:(Int)->Unit) {
    Column(Modifier.fillMaxWidth(),horizontalAlignment=Alignment.CenterHorizontally,
        verticalArrangement=Arrangement.spacedBy(8.dp)){
        Text(starDescription(stars),Modifier.semantics{liveRegion=LiveRegionMode.Polite},
            style=MaterialTheme.typography.titleSmall,color=Ink)
        FlowRow(Modifier.fillMaxWidth().selectableGroup(),horizontalArrangement=Arrangement.SpaceBetween){
            for(n in 1..5){
                Box(Modifier.size(48.dp).clip(RoundedCornerShape(13.dp))
                    .background(if(stars==n)Color(0xFFFFF1CC) else Color.Transparent)
                    .selectable(selected=stars==n,enabled=enabled,role=Role.RadioButton,onClick={onSelect(n)})
                    .semantics{text=AnnotatedString("$n 星")},contentAlignment=Alignment.Center){
                    StarGlyph(if(n<=stars)1f else 0f,35.dp)
                }
            }
        }
    }
}

@Composable
internal fun RatingEntry(b:Bites,summary:J?,id:String,place:Boolean=false,
                         modifier:Modifier=Modifier,compact:Boolean=false,meal:String=""){
    val average=summary?.publishedAverage()
    val label=summary?.ratingLabel() ?: "评分暂不可用"
    val name=if(place)"店铺" else "菜品"
    val route=if(place)Route.PlaceReviews else Route.OfferReviews
    val shape=RoundedCornerShape(if(compact)9.dp else 13.dp)
    val scoreText=when{
        summary==null->name+label
        place && summary.i("count")==0->"店铺 0 人评价 · $label"
        place->label
        average==null->"菜品 $label"
        compact->average.toString()
        else->summary.i("count").toString()+" 人评价"
    }
    Box(modifier.heightIn(min=48.dp).widthIn(min=48.dp).clip(shape)
        .clickable(enabled=!b.busy && validId(id),role=Role.Button){
            b.open(Target(route,obj("meal" to meal),id))
        }.semantics{contentDescription="查看"+name+"口碑，"+label},contentAlignment=Alignment.CenterStart){
        val panel=if(compact)Modifier.border(1.dp,Color(0xFFF6E5C2),shape).heightIn(min=32.dp)
            else Modifier.fillMaxWidth().heightIn(min=52.dp)
        Row(panel.background(StarSurface,shape).padding(horizontal=if(compact)6.dp else 10.dp,vertical=4.dp),
            verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(4.dp)){
            FlowRow(if(compact)Modifier.weight(1f,fill=false) else Modifier.weight(1f),
                horizontalArrangement=Arrangement.spacedBy(5.dp)){
                if(average!=null){
                    if(!compact && !place)Text(average.toString(),Modifier.align(Alignment.CenterVertically),
                        color=StarInk,fontSize=22.sp,fontWeight=FontWeight.Bold)
                    Box(Modifier.align(Alignment.CenterVertically)){ StarRow(average,if(compact)14.dp else 20.dp) }
                }
                Text(scoreText,Modifier.align(Alignment.CenterVertically),
                    color=if(compact)StarInk else Muted,
                    style=if(compact)MaterialTheme.typography.labelSmall else MaterialTheme.typography.bodySmall)
            }
            Icon(Icons.Outlined.ChevronRight,null,Modifier.size(if(compact)14.dp else 18.dp),tint=StarInk)
        }
    }
}

@Composable
internal fun RatingOverview(summary:J) {
    val average=summary.publishedAverage()
    val n=summary.i("count")
    if(average==null){
        Column(Modifier.fillMaxWidth().semantics{contentDescription=summary.ratingLabel()}.background(Color(0xFFF8F6F2),RoundedCornerShape(14.dp)).padding(14.dp),
            verticalArrangement=Arrangement.spacedBy(6.dp)){
            Text(when {
                summary.opt("count") !is Int || n<0 -> "评分暂不可用"
                n==0->"还没有人评价"
                n<5 || summary.s("sample")=="样本少" -> "仅有 $n 人评价"
                else -> "评分暂不可用"
            },style=MaterialTheme.typography.titleSmall)
            Text(when{
                n==0 && summary.opt("count") is Int->"吃过后可以分享体验。"
                n in 1..4 || summary.s("sample")=="样本少"->"样本较少，暂不展示均分和趋势。"
                else->"请刷新评价后再看。"
            },color=Muted,style=MaterialTheme.typography.bodySmall)
        }
        return
    }
    val bars=summary.publishedDistribution()
    @Composable fun RatingTotal(modifier:Modifier){
        Column(modifier.semantics{contentDescription=summary.ratingLabel()},
            horizontalAlignment=Alignment.CenterHorizontally){
            Text(average.toString(),fontSize=36.sp,lineHeight=45.sp,fontWeight=FontWeight.Bold,color=Ink)
            StarRow(average)
            Text("$n 人评价",color=Muted,style=MaterialTheme.typography.bodySmall)
        }
    }
    @Composable fun Bars(modifier:Modifier){
        Column(modifier,verticalArrangement=Arrangement.spacedBy(3.dp)){
            bars.forEachIndexed { index,count->
                val star=5-index
                Row(Modifier.fillMaxWidth().clearAndSetSemantics{contentDescription="$star 星 · $count 人"},
                    horizontalArrangement=Arrangement.spacedBy(8.dp),verticalAlignment=Alignment.CenterVertically){
                    Text(star.toString(),fontWeight=FontWeight.Bold,style=MaterialTheme.typography.labelSmall)
                    Box(Modifier.weight(1f).height(6.dp).background(Color(0xFFF3EDE7),RoundedCornerShape(4.dp))){
                        if(count>0)Box(Modifier.fillMaxWidth(count.toFloat()/n).fillMaxHeight()
                            .background(Jade,RoundedCornerShape(4.dp)))
                    }
                    Text(count.toString(),style=MaterialTheme.typography.bodySmall,fontSize=12.sp,lineHeight=17.sp)
                }
            }
        }
    }
    val scale=LocalDensity.current.fontScale
    BoxWithConstraints(Modifier.fillMaxWidth()){
        if(bars.isEmpty())RatingTotal(Modifier.fillMaxWidth())
        else if(scale>1.3f || maxWidth<240.dp){
            Column(verticalArrangement=Arrangement.spacedBy(12.dp)){
                RatingTotal(Modifier.fillMaxWidth())
                Bars(Modifier.fillMaxWidth())
            }
        }else Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,
            horizontalArrangement=Arrangement.spacedBy(12.dp)){
            RatingTotal(Modifier.weight(1f))
            Bars(Modifier.weight(1.15f))
        }
    }
}
