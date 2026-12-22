package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

@Composable
fun FirstProfile(cfg:J, busy:Boolean, error:String, verify:(()->Unit)?, submit:(J)->Unit) {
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
    Column(Modifier.fillMaxSize().padding(horizontal=18.dp,vertical=8.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment=Alignment.CenterVertically){
            Text("先认识一下你的口味", Modifier.weight(1f).semantics{heading()},
                style=MaterialTheme.typography.headlineSmall)
            ProfileAction("跳过",enabled,skip)
        }
        if(busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        Column(Modifier.weight(1f).verticalScroll(remember{ScrollState(0)})){
            Text("选几项，第一餐就能按你的条件找。",color=Muted,style=MaterialTheme.typography.bodyMedium)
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
            else ChoiceGroup {
                val values=cfg.getJSONArray("budgets")
                repeat(minOf(values.length(),4)){i->
                    val v=values.getInt(i).toString()
                    ChoicePill("$v 元",v==amount,enabled){amount=if(v==amount)"" else v}
                }
                ProfileAction("更多",enabled){editAmount=true}
            }
            ChoiceLabel("偏爱的口味","可多选，未选的口味保持未知。")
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
            Spacer(Modifier.height(16.dp))
            Text("这些条件只用于你的推荐，约饭时不公开。随时可以修改。",
                Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceVariant,RoundedCornerShape(12.dp))
                    .padding(14.dp),style=MaterialTheme.typography.bodySmall,color=Muted)
        }
        if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)
        if(verify!=null){
            ProfilePending()
            Secondary("核对并重试",Modifier.fillMaxWidth(),!busy,verify)
        }else Primary("按我的口味选餐",Modifier.fillMaxWidth().padding(vertical=8.dp),enabled && validAmount(amount)){
            if (campus.isBlank() && place.isBlank() && amount.isEmpty() &&
                likes.isEmpty() && avoids.isEmpty() && spice.isBlank() && !strict) {
                confirmSkip=true
            } else submit(obj("onboardingState" to "completed","campus" to campus,"place" to place,
                (if(amount.contains("."))"budgetCents" else "budget") to (if(amount.contains("."))parseFen(amount) else amount.toIntOrNull()),"likes" to likes,"avoids" to avoids,
                "spice" to spice,"strictNoSpice" to strict))
        }
    }
}
