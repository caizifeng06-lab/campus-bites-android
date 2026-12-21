package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Restaurant
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp

internal fun receiptIsCurrent(response:J,person:J):Boolean{
    val written=response.opt("revision") as? Int ?:return false
    val head=if(response.has("currentRevision"))response.opt("currentRevision") as? Int ?:return false else written
    val loaded=person.opt("revision") as? Int ?:return false
    return written>0 && head>=written && loaded>=head
}

/** A private, session-only pointer. Never choose a receipt by dish name or list order. */
internal data class MealCompletion(val request:String,val meal:String,val revision:Int) {
    fun lookup(person:J)=person.rows("meals").singleOrNull{it.id()==meal}
    fun canUndo(person:J)=person.i("revision")==revision && lookup(person)!=null

    companion object{
        fun resolve(request:String,response:J,person:J):MealCompletion? {
            if(response.s("requestId")!=request || response.s("resource")!="meals")return null
            val id=response.o("result").id().ifBlank{response.s("liveMealId")}
            val revision=response.opt("revision") as? Int ?:return null
            if(id.isEmpty() || !receiptIsCurrent(response,person))return null
            return MealCompletion(request,id,revision).takeIf{it.lookup(person)!=null}
        }
    }
}

@Composable
internal fun MissingMealPhoto(){
    Icon(Icons.Outlined.Restaurant,"暂无可用图片",Modifier.size(24.dp),tint=Muted)
}

@Composable
internal fun MealResult(b:Bites,receipt:MealCompletion,row:J){
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp),
        verticalArrangement=Arrangement.spacedBy(12.dp)){
        Text("已记录",style=MaterialTheme.typography.headlineMedium,
            modifier=Modifier.semantics{heading();liveRegion=LiveRegionMode.Polite})
        Text(row.s("day")+" · "+row.s("period"),style=MaterialTheme.typography.bodySmall,color=Muted)
        val photo=row.optJSONObject("media")
        if(photo!=null && photo.s("offerId")==row.s("offer") &&
            CloudApi.photoRef(photo,now=LocalServerTime.current)!=null){
            CloudPhoto(photo,Modifier.fillMaxWidth().height(162.dp))
        }else if(row.s("offer").isNotBlank()){
            Row(horizontalArrangement=Arrangement.spacedBy(8.dp),
                verticalAlignment=androidx.compose.ui.Alignment.CenterVertically){
                MissingMealPhoto()
                Text(row.s("category").ifBlank{"菜品"}+" · 暂无可用图片",style=MaterialTheme.typography.bodySmall,color=Muted)
            }
        }
        Column(Modifier.fillMaxWidth().background(Mint,RoundedCornerShape(16.dp)).padding(16.dp),
            verticalArrangement=Arrangement.spacedBy(6.dp)){
            Text(row.s("name"),style=MaterialTheme.typography.titleLarge)
            Text(row.s("location"),style=MaterialTheme.typography.bodyMedium)
            Text(listOf(row.s("spec"),row.money()).filter{it.isNotEmpty()}.joinToString(" · "),
                style=MaterialTheme.typography.titleMedium,color=Jade)
        }
        val ready=!b.busy && b.uncertain==null
        if(receipt.canUndo(b.me))
            Secondary("撤销记餐",Modifier.fillMaxWidth(),ready){b.undoMeal(receipt)}
        Text("反馈仅自己可见，随时可以到记录里补充或撤回。",color=Muted,style=MaterialTheme.typography.bodySmall)
        Secondary("补充反馈",Modifier.fillMaxWidth(),ready){b.open(Target(Route.Records,id=row.id()))}
        Secondary("查看记录",Modifier.fillMaxWidth(),ready){b.go(Route.Records)}
        PlaceReviewLink(b,row.s("placeId"),row.id())
        TextButton({b.continueChoosing()},enabled=ready){Text("继续选餐")}
    }
}
