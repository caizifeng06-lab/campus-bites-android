package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp

@Composable
internal fun ChoiceLabel(text: String, hint: String = "") {
    Text(text, Modifier.padding(top = 12.dp).semantics { heading() },
        style = MaterialTheme.typography.titleMedium)
    if (hint.isNotEmpty()) Text(hint, color = Muted, style = MaterialTheme.typography.bodySmall)
}

@Composable
internal fun ChoicePill(label: String, active: Boolean, enabled: Boolean = true, onClick: () -> Unit) {
    val outline = RoundedCornerShape(13.dp)
    Box(Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).clip(outline)
        .selectable(selected = active, enabled = enabled, role = Role.Button, onClick = onClick)
        .padding(vertical = 4.dp)) {
        Text(label, Modifier.defaultMinSize(minWidth = 48.dp, minHeight = 40.dp)
            .background(if (active) Mint else Color.White, outline)
            .border(1.dp, if (active) Jade else MaterialTheme.colorScheme.outlineVariant, outline)
            .padding(horizontal = 13.dp, vertical = 9.dp),
            style = MaterialTheme.typography.titleSmall, color = if (active) Jade else Ink)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ChoiceGroup(content: @Composable FlowRowScope.() -> Unit) {
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(7.dp), content = content)
}

internal fun Set<String>.toggleChoice(name: String): Set<String> =
    if (name in this) this - name else this + name

@Composable
internal fun ChoicePlace(places: List<String>, value: String?, meal: Boolean, change: (String?) -> Unit) {
    var expanded by remember(places) { mutableStateOf(false) }
    ChoiceGroup {
        if (meal) ChoicePill("跟随档案", value == null) { change(null) }
        ChoicePill("不限地点", value == "") { change("") }
        ChoicePill(value.orEmpty().ifEmpty { "选择地点" }, !value.isNullOrEmpty()) { expanded = !expanded }
    }
    if (expanded) {
        if (places.isEmpty()) Text("这个校区暂无可选地点", color = Muted)
        ChoiceGroup {
            places.forEach { name ->
                ChoicePill(name, value == name) { change(name); expanded = false }
            }
        }
    }
}

@Composable
internal fun ChoiceBudget(cfg: J, value: String, meal: Boolean, change: (String) -> Unit) {
    val values = cfg.getJSONArray("budgets")
    val presets = List(values.length()) { values.getInt(it).toString() }
    var custom by remember { mutableStateOf(value.isNotEmpty() && value !in presets) }
    ChoiceGroup {
        ChoicePill(if (meal) "跟随默认" else "不指定", value.isEmpty() && !custom) {
            custom = false
            change("")
        }
        presets.forEach { amount ->
            ChoicePill("$amount 元", !custom && amount == value) { custom = false; change(amount) }
        }
        ChoicePill("自定预算", custom) { custom = true }
    }
    if (custom) {
        val focus = LocalFocusManager.current
        val invalid = !validAmount(value)
        OutlinedTextField(value, { raw -> if (raw.all { it in '0'..'9' }) change(raw) },
            Modifier.fillMaxWidth().padding(top = 4.dp), singleLine = true,
            label = { Text(if (meal) "本餐金额" else "常用金额") },
            suffix = { Text("元") }, shape = RoundedCornerShape(14.dp),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
            isError = invalid, supportingText = { if (invalid) Text("请输入 1 至 500 的整数") })
    }
}

// Same input domain as the API. Presets and defaults always come from the active configuration.
internal fun validAmount(amount: String) = amount.isEmpty() || (amount.toIntOrNull() ?: 0) in 1..500

@Composable
fun Profile(b: Bites) {
    val cfg = b.cfg
    val original = b.me.o("profile")
    var campus by remember(original) { mutableStateOf(original.s("campus")) }
    var place by remember(original) { mutableStateOf(original.s("place")) }
    var amount by remember(original) { mutableStateOf(original.s("budget")) }
    var likes by remember(original) { mutableStateOf(original.strings("likes").toSet()) }
    var avoids by remember(original) { mutableStateOf(original.strings("avoids").toSet()) }
    var spice by remember(original) { mutableStateOf(original.s("spice")) }

    var strict by remember(original) { mutableStateOf(original.optBoolean("strictNoSpice")) }
    var clear by remember(original) { mutableStateOf(false) }
    val patch = J().apply {
        if (strict != original.optBoolean("strictNoSpice")) put("strictNoSpice", strict)
        if (campus != original.s("campus")) put("campus", campus)
        if (place != original.s("place")) put("place", place)
        if (amount != original.s("budget")) put("budget", amount.toIntOrNull() ?: J.NULL)
        if (likes != original.strings("likes").toSet()) put("likes", A(likes))
        if (avoids != original.strings("avoids").toSet()) put("avoids", A(avoids))
        if (spice != original.s("spice")) put("spice", spice)
        if (length()>0) put("onboardingState","completed")
    }
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal = 18.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text("口味档案", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
        Text("以下为自填档案。本餐单独设置的预算和条件会保留。", color = Muted,
            style = MaterialTheme.typography.bodyMedium)
        ChoiceLabel("常去校区")
        ChoiceGroup {
            (listOf("") + cfg.strings("campuses")).forEach { site ->
                ChoicePill(site.ifEmpty { "不指定" }, campus == site) {
                    if (campus != site) { campus = site; place = "" }
                }
            }
        }
        if (campus.isNotEmpty()) {
            ChoiceLabel("常去食堂")
            ChoicePlace(b.placesFor(campus), place, false) { place = it.orEmpty() }
        }
        ChoiceLabel("常用预算", "未指定时使用云端默认预算 " + cfg.i("defaultBudget") + " 元。")
        ChoiceBudget(cfg, amount, false) { amount = it }
        HorizontalDivider(Modifier.padding(top = 8.dp))
        ChoiceLabel("喜欢的口味", "多选，优先推荐匹配的菜。")
        ChoiceGroup {
            (cfg.strings("tastes") + likes).distinct().forEach { label ->
                ChoicePill(label, label in likes) { likes = likes.toggleChoice(label) }
            }
        }
        ChoiceLabel("辣度偏好", "少吃辣只影响排序。完全不吃辣会排除未确认不辣的菜。")
        ChoiceGroup {
            (listOf("") + cfg.strings("spice")).forEach { label ->
                ChoicePill(if(label=="不辣")"尽量不辣" else label.ifEmpty { "都可以" }, label == spice && !strict) { spice = label; strict=false }
            }
            if ("不辣" in cfg.strings("tags") || strict)
                ChoicePill("完全不吃辣",strict) { strict=!strict;spice="" }
        }
        ChoiceLabel("长期忌口", "会排除含这些食材或配料未知的菜。"+cfg.s("ingredientHint"))
        ChoiceGroup {
            (cfg.strings("allergens") + avoids).distinct().forEach { label ->
                ChoicePill(label, label in avoids) { avoids = avoids.toggleChoice(label) }
            }
        }
        if (avoids.isNotEmpty()) {
            Text("长期避" + avoids.joinToString("、"), color = Jade, style = MaterialTheme.typography.titleSmall)
        }
        Primary("保存档案", Modifier.fillMaxWidth().padding(vertical = 12.dp),
            enabled = !b.busy && patch.length() > 0 && validAmount(amount)) {
            b.save("profile", patch, "档案已保存", Route.Home)
        }
        if(!clear) TextButton({clear=true},enabled=!b.busy){Text("清除自填档案")}
        else {
            Text("仅清除自填偏好和忌口，保留就餐记录及已确认的反馈。")
            Secondary("确认清除",enabled=!b.busy){
                b.save("profile",obj("campus" to "","place" to "","budget" to null,
                    "likes" to emptyList<String>(),"avoids" to emptyList<String>(),
                    "spice" to "","strictNoSpice" to false,"onboardingState" to "skipped"),"自填档案已清除",Route.Home)
            }
            TextButton({clear=false}){Text("取消")}
        }
        val feedback = b.me.rows("meals").filter { it.s("action").isNotEmpty() && it.s("action") != "仅记录" }
        val suggestion = b.rank.o("feedbackSuggestion")
        if (feedback.isNotEmpty() || suggestion.s("action").isNotEmpty()) {
            HorizontalDivider()
            ChoiceLabel("近期反馈", "来自已确认的就餐记录，独立于长期忌口。")
            feedback.take(3).forEach { row ->
                Text(listOf(row.s("day"), row.s("name"), row.s("action")).filter { it.isNotEmpty() }
                    .joinToString(" · "), style = MaterialTheme.typography.bodyMedium)
            }
            if (suggestion.s("action").isNotEmpty()) {
                Text("待确认建议 · " + suggestion.s("action") + "（来自 " +
                    suggestion.strings("sources").size + " 条记录）", color = Jade)
            }
            Secondary("查看反馈来源", Modifier.fillMaxWidth(), !b.busy) { b.go(Route.Feedback) }
        }
        Spacer(Modifier.height(12.dp))
    }
}
