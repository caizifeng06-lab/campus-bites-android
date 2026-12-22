package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp

@Composable
fun FirstProfile(cfg:J, busy:Boolean, error:String, verify:(()->Unit)?, submit:(J)->Unit) =
    FirstProfile(cfg,busy,error,verify,submit,emptyList())

@Composable
fun FirstProfile(cfg:J, busy:Boolean, error:String, verify:(()->Unit)?, submit:(J)->Unit,
                 photos:List<J> = emptyList()) {
    var campus by remember { mutableStateOf("") }
    var place by remember { mutableStateOf("") }
    var amount by remember { mutableStateOf("") }
    var likes by remember { mutableStateOf(emptySet<String>()) }
    var avoids by remember { mutableStateOf(emptySet<String>()) }
    var spice by remember { mutableStateOf("") }
    var strict by remember { mutableStateOf(false) }
    var showAvoids by remember { mutableStateOf(false) }
    var editAmount by remember { mutableStateOf(false) }
    val enabled=!busy && verify==null
    var confirmSkip by remember(enabled) { mutableStateOf(false) }
    val skip = { submit(obj("onboardingState" to "skipped")) }
    if (confirmSkip) AlertDialog(
        onDismissRequest = { confirmSkip=false },
        title = { Text("还没有填写口味") },
        text = { Text("跳过后先按默认条件选餐，随时可以在首页补充口味。") },
        confirmButton = { ProfileAction("确认跳过",enabled){confirmSkip=false;skip()} },
        dismissButton = { ProfileAction("继续填写"){confirmSkip=false} }
    )
    val focus=LocalFocusManager.current
    val pictures=entryPhotos(photos)
    Column(Modifier.fillMaxSize().planBackground().padding(horizontal=16.dp,vertical=6.dp)) {
        PlanBar("建立口味档案",{if(enabled)skip()}){
            OutlinedButton(skip,Modifier.heightIn(min=48.dp),enabled=enabled,
                contentPadding=PaddingValues(horizontal=12.dp,vertical=6.dp),
                colors=ButtonDefaults.outlinedButtonColors(containerColor=Color.White,contentColor=Ink),
                border=BorderStroke(1.dp,DividerA)){
                Text("跳过")
                Spacer(Modifier.width(4.dp))
                Icon(Icons.AutoMirrored.Outlined.ArrowForward,null,Modifier.size(16.dp))
            }
        }
        if(busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        PlanCard(Modifier.weight(1f,fill=false)){
            Column(Modifier.weight(1f,fill=false).verticalScroll(remember{ScrollState(0)})){
                Text("先认识一下你的口味",Modifier.semantics{heading()},style=MaterialTheme.typography.titleMedium)
                Text("选几项就好，之后可以在“我的”里调整。",Modifier.padding(top=4.dp),
                    color=Muted,style=MaterialTheme.typography.bodySmall)
                if(pictures.isNotEmpty()){
                    Spacer(Modifier.height(10.dp))
                    Row(Modifier.fillMaxWidth().height(78.dp),horizontalArrangement=Arrangement.spacedBy(6.dp)){
                        for(photo in pictures) CloudPhoto(photo,Modifier.weight(1f).fillMaxHeight())
                    }
                    if(photos.any{it.isDemoDish()}) DemoBadge()
                }
                ChoiceLabel("平时在哪吃")
                ChoiceGroup {
                    cfg.strings("campuses").forEach{site->
                        ChoicePill(site,campus==site,enabled){
                            campus=if(campus==site)"" else site
                            place=""
                        }
                    }
                }
                if(campus.isNotBlank())ChoicePlace(cfg.o("placesByCampus").strings(campus),place,false,enabled){place=it.orEmpty()}
                ChoiceLabel("每餐最多花多少")
                if(editAmount) ChoiceBudget(cfg,amount,false,enabled){amount=it}
                else {
                    OutlinedTextField(amount,{amount=it},Modifier.fillMaxWidth().padding(vertical=4.dp)
                        .semantics{contentDescription="每餐预算，单位元"},
                        singleLine=true,enabled=enabled,shape=RoundedCornerShape(14.dp),
                        placeholder={Text("留空使用默认预算")},suffix={Text("元")},
                        keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Decimal,imeAction=ImeAction.Done),
                        keyboardActions=KeyboardActions(onDone={focus.clearFocus()}),
                        colors=OutlinedTextFieldDefaults.colors(unfocusedBorderColor=DividerA),
                        isError=!validAmount(amount))
                    if(!validAmount(amount))Text("请输入 0.01 至 500 元，最多两位小数",
                        color=MaterialTheme.colorScheme.error,style=MaterialTheme.typography.bodySmall)
                    ChoiceGroup {
                        val values=cfg.getJSONArray("budgets")
                        repeat(minOf(values.length(),4)){i->
                            val v=values.getInt(i).toString()
                            ChoicePill("$v 元",v==amount,enabled){amount=if(v==amount)"" else v}
                        }
                        ProfileAction("更多",enabled){focus.clearFocus(); editAmount=true}
                    }
                }
                ChoiceLabel("偏爱的口味","可多选")
                ChoiceGroup {
                    cfg.strings("tastes").forEach { tag->
                        ChoicePill(tag,tag in likes,enabled){likes=likes.toggleChoice(tag)}
                    }
                }
                ChoiceLabel("吃辣习惯")
                ChoiceGroup {
                    cfg.strings("spice").forEach{tag->
                        ChoicePill(if(tag=="不辣")"少吃辣" else tag,spice==tag,enabled){
                            strict=false
                            spice=if(spice==tag)"" else tag
                        }
                    }
                    if("不辣" in cfg.strings("tags"))ChoicePill("完全不吃辣",strict,enabled){
                        strict=!strict
                        spice=""
                    }
                }
                if(strict) Text("只推荐明确标注不辣的菜。",style=MaterialTheme.typography.bodySmall,color=Muted)
                Row(verticalAlignment=Alignment.CenterVertically){
                    Text("一定要避开的食材",Modifier.weight(1f),style=MaterialTheme.typography.titleMedium)
                    ProfileAction(if(showAvoids)"收起" else "选择忌口",enabled){showAvoids=!showAvoids}
                }
                if(showAvoids) ChoiceGroup{
                    cfg.strings("allergens").forEach{food->
                        ChoicePill(food,food in avoids,enabled){avoids=avoids.toggleChoice(food)}
                    }
                }
                Text(if(avoids.isEmpty())"未填写。勾选后，配料不清楚的菜也会排除。"
                    else "避开"+avoids.joinToString("、")+"及配料未知的菜，请到窗口复核。",
                    style=MaterialTheme.typography.bodySmall,color=Muted)
                Text("这些条件只用于你的推荐，约饭时不公开。",Modifier.padding(top=8.dp),
                    style=MaterialTheme.typography.bodySmall,color=Muted)
            }
            Spacer(Modifier.height(10.dp))
            if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
            if(verify!=null){
                ProfilePending()
                Secondary("核对并重试",Modifier.fillMaxWidth(),!busy,verify)
            }else EntryButton("按我的口味选餐",Icons.Outlined.Check,enabled=enabled && validAmount(amount),primary=true){
                focus.clearFocus()
                if (campus.isBlank() && place.isBlank() && amount.isEmpty() &&
                    likes.isEmpty() && avoids.isEmpty() && spice.isBlank() && !strict) {
                    confirmSkip=true
                } else submit(obj("onboardingState" to "completed","campus" to campus,"place" to place,
                    (if(amount.contains("."))"budgetCents" else "budget") to (if(amount.contains("."))parseFen(amount) else amount.toIntOrNull()),"likes" to likes,"avoids" to avoids,
                    "spice" to spice,"strictNoSpice" to strict))
            }
        }
    }
}
