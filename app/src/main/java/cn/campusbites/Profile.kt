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
internal fun ChoicePlace(places: List<String>, value: String?, meal: Boolean,
                         enabled: Boolean = true, change: (String?) -> Unit) {
    var expanded by remember(places) { mutableStateOf(false) }
    ChoiceGroup {
        if (meal) ChoicePill("跟随档案", value == null, enabled) { change(null) }
        ChoicePill("不限地点", value == "", enabled) { change("") }
        ChoicePill(value.orEmpty().placeText().ifEmpty { "选择地点" }, !value.isNullOrEmpty(), enabled) { expanded = !expanded }
    }
    if (expanded) {
        if (places.isEmpty()) Text("这个校区暂无可选地点", color = Muted)
        ChoiceGroup {
            places.forEach { name ->
                ChoicePill(name.placeText(), value == name, enabled) { change(name); expanded = false }
            }
        }
    }
}

@Composable
internal fun ChoiceBudget(cfg: J, value: String, meal: Boolean,
                          enabled: Boolean = true, change: (String) -> Unit) {
    val values = cfg.getJSONArray("budgets")
    val presets = List(values.length()) { values.getInt(it).toString() }
    var custom by remember { mutableStateOf(value.isNotEmpty() && value !in presets) }
    ChoiceGroup {
        ChoicePill(if (meal) "跟随默认" else "不指定", value.isEmpty() && !custom, enabled) {
            custom = false
            change("")
        }
        presets.forEach { amount ->
            ChoicePill("$amount 元", !custom && amount == value, enabled) { custom = false; change(amount) }
        }
        ChoicePill("自定预算", custom, enabled) { custom = true }
    }
    if (custom) {
        val focus = LocalFocusManager.current
        val invalid = !validAmount(value)
        OutlinedTextField(value, { raw -> change(raw) },
            Modifier.fillMaxWidth().padding(top = 4.dp), singleLine = true, enabled = enabled,
            label = { Text(if (meal) "本餐金额" else "常用金额") },
            suffix = { Text("元") }, shape = RoundedCornerShape(14.dp),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
            isError = invalid, supportingText = { if (invalid) Text("请输入 0.01 至 500 元，最多两位小数") })
    }
}

// Same input domain as the API. Presets and defaults always come from the active configuration.
internal fun validAmount(amount: String) = amount.isEmpty() || parseFen(amount)!=null

@Composable
internal fun ProfileAction(label:String, enabled:Boolean=true, onClick:()->Unit) {
    TextButton(onClick, Modifier.sizeIn(minWidth=48.dp,minHeight=48.dp), enabled=enabled) {
        Text(label)
    }
}

@Composable
internal fun ProfilePending() {
    Text("上次提交结果待确认，核对后才能修改。", Modifier.semantics { liveRegion=LiveRegionMode.Polite },
        color = Ink, style = MaterialTheme.typography.bodyMedium)
}

@Composable
fun Profile(b: Bites) {
    val cfg = b.cfg
    val original = b.me.o("profile")
    val enabled = !b.busy && b.uncertain == null
    val submitted = b.uncertain?.takeIf { it.resource=="profile" }?.payload?.o("data")
    // Retrying replays the exact submitted patch, even after leaving and reopening
    // this page. Show those values without changing the last confirmed snapshot.
    val displayed = remember(original, submitted) {
        if (submitted==null) original else J(original.toString()).apply {
            submitted.keys().forEach { put(it,submitted.get(it)) }
        }
    }
    var campus by remember(displayed) { mutableStateOf(displayed.s("campus")) }
    var place by remember(displayed) { mutableStateOf(displayed.s("place")) }
    var amount by remember(displayed) { mutableStateOf(displayed.amountText()) }
    var likes by remember(displayed) { mutableStateOf(displayed.strings("likes").toSet()) }
    var avoids by remember(displayed) { mutableStateOf(displayed.strings("avoids").toSet()) }
    var spice by remember(displayed) { mutableStateOf(displayed.s("spice")) }

    var strict by remember(displayed) { mutableStateOf(displayed.optBoolean("strictNoSpice")) }
    var clear by remember(displayed) { mutableStateOf(false) }
    val patch = J().apply {
        if (strict != original.optBoolean("strictNoSpice")) put("strictNoSpice", strict)
        if (campus != original.s("campus")) put("campus", campus)
        if (place != original.s("place")) put("place", place)
        if (amount != original.amountText()) setLimit(parseFen(amount),nullable=true)
        if (likes != original.strings("likes").toSet()) put("likes", A(likes))
        if (avoids != original.strings("avoids").toSet()) put("avoids", A(avoids))
        if (spice != original.s("spice")) put("spice", spice)
        if (length()>0) put("onboardingState","completed")
    }
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(horizontal = 18.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text("口味档案", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
        if (b.uncertain!=null) ProfilePending()
        Text("以下为自填档案。本餐单独设置的预算和条件会保留。", color = Muted,
            style = MaterialTheme.typography.bodyMedium)
        ChoiceLabel("常去校区")
        ChoiceGroup {
            (listOf("") + cfg.strings("campuses")).forEach { site ->
                ChoicePill(site.ifEmpty { "不指定" }, campus == site, enabled) {
                    if (campus != site) { campus = site; place = "" }
                }
            }
        }
        if (campus.isNotEmpty()) {
            ChoiceLabel("常去食堂")
            ChoicePlace(b.placesFor(campus), place, false, enabled) { place = it.orEmpty() }
        }
        ChoiceLabel("常用预算", "未指定时使用默认预算 " + cfg.i("defaultBudget") + " 元。")
        // The custom/preset switch also belongs to this specific draft.
        key(displayed) { ChoiceBudget(cfg, amount, false, enabled) { amount = it } }
        HorizontalDivider(Modifier.padding(top = 8.dp))
        ChoiceLabel("喜欢的口味", "多选，优先推荐匹配的菜。")
        ChoiceGroup {
            (cfg.strings("tastes") + likes).distinct().forEach { label ->
                ChoicePill(label, label in likes, enabled) { likes = likes.toggleChoice(label) }
            }
        }
        ChoiceLabel("辣度偏好", "少吃辣只影响排序。完全不吃辣会排除未确认不辣的菜。")
        ChoiceGroup {
            (listOf("") + cfg.strings("spice")).forEach { label ->
                ChoicePill(if(label=="不辣")"尽量不辣" else label.ifEmpty { "都可以" }, label == spice && !strict, enabled) { spice = label; strict=false }
            }
            if ("不辣" in cfg.strings("tags") || strict)
                ChoicePill("完全不吃辣",strict, enabled) { strict=!strict;spice="" }
        }
        ChoiceLabel("长期忌口", "会排除含这些食材或配料未知的菜。"+cfg.s("ingredientHint"))
        ChoiceGroup {
            (cfg.strings("allergens") + avoids).distinct().forEach { label ->
                ChoicePill(label, label in avoids, enabled) { avoids = avoids.toggleChoice(label) }
            }
        }
        if (avoids.isNotEmpty()) {
            Text("长期避" + avoids.joinToString("、"), color = Jade, style = MaterialTheme.typography.titleSmall)
        }
        Primary("保存档案", Modifier.fillMaxWidth().padding(vertical = 12.dp),
            enabled = enabled && patch.length() > 0 && validAmount(amount)) {
            b.save("profile", patch, "档案已保存", Route.Home)
        }
        if(!clear) ProfileAction("清除自填档案", enabled){clear=true}
        else {
            Text("仅清除自填偏好和忌口，保留就餐记录及已确认的反馈。")
            Secondary("确认清除",enabled=enabled){
                b.save("profile",obj("campus" to "","place" to "","budget" to null,
                    "likes" to emptyList<String>(),"avoids" to emptyList<String>(),
                    "spice" to "","strictNoSpice" to false,"onboardingState" to "skipped"),"自填档案已清除",Route.Home)
            }
            ProfileAction("取消"){clear=false}
        }
        val sources=b.feedbackSources()
        if (sources.active.isNotEmpty() || sources.pendingCount>0 || sources.unmatched) {
            HorizontalDivider()
            ChoiceLabel("近期反馈", "来自已确认的就餐记录，独立于长期忌口。")
            sources.active.forEach { row ->
                Text(listOf(row.s("day"), row.s("name"), row.s("action")).filter { it.isNotEmpty() }
                    .joinToString(" · "), style = MaterialTheme.typography.bodyMedium)
                val context=listOf(row.s("period"),row.s("location"),row.s("spec")).filter{it.isNotBlank()}
                if(context.isNotEmpty())Text(context.joinToString(" · "),color=Muted,style=MaterialTheme.typography.bodySmall)
            }
            if (sources.unmatched) Text("部分调整还需刷新核对。",color=Muted)
            if (sources.pendingCount>0) {
                Text("待确认建议 · 以后少油（来自 "+sources.pendingCount+" 条记录）", color = Jade)
            }
            Secondary("查看反馈来源", Modifier.fillMaxWidth(), enabled) { b.go(Route.Feedback) }
        }
        Spacer(Modifier.height(12.dp))
    }
}
