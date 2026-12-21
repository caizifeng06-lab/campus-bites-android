package cn.campusbites

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Undo
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

@Composable
private fun HomeLink(text: String, b: Bites, icon: ImageVector? = null, label: String = "", action: () -> Unit) {
    TextButton(onClick = action, enabled = !b.busy,
        modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics {
            if (label.isNotEmpty()) contentDescription = label
        }, contentPadding = PaddingValues(horizontal = 8.dp, vertical = 6.dp)) {
        if (icon != null) {
            Icon(icon, null, Modifier.size(17.dp))
            Spacer(Modifier.width(5.dp))
        }
        Text(text, style = MaterialTheme.typography.titleSmall)
    }
}

private enum class HomePanel { Results, Filters, Reset }

@Composable
fun Home(b: Bites) {
    var panel by remember(b.rank) { mutableStateOf(HomePanel.Results) }
    val scroll = b.scroll()
    // Preserve the reading position when returning from a detail or cancelled sign-in.
    var last by remember { mutableStateOf(b.rank) }
    LaunchedEffect(b.rank) {
        if (last !== b.rank) {
            scroll.scrollTo(0)
            last = b.rank
        }
    }
    if (panel != HomePanel.Results) {
        val close = { panel = HomePanel.Results }
        BackHandler { if (!b.busy) close() }
        if (panel == HomePanel.Filters) FilterEditor(b, close) else ResetMeal(b, close)
        return
    }
    val rows = b.rank.rows()
    val chosen = b.chosen
    val featured = chosen ?: rows.firstOrNull()
    val sections = b.cfg.strings("homeSections")
    val flags = b.cfg.o("flags")
    Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(horizontal = 16.dp, vertical = 6.dp),
        verticalArrangement = Arrangement.spacedBy(9.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(b.f.campus + "校区 · " + b.f.period, Modifier.weight(1f).semantics { heading() },
                style = MaterialTheme.typography.headlineSmall)
            HomeLink("口味档案", b, Icons.Outlined.Tune) { b.go(Route.Profile) }
        }
        sections.forEach { section ->
            when (section) {
                "条件" -> Conditions(b) { panel = HomePanel.Filters }
                "公告" -> if (flags.optBoolean("showNotice") && b.cfg.s("announcement").isNotBlank())
                    HomeNotice(b.cfg.s("announcement"))
                "首选" -> if (featured != null) Featured(b, featured, chosen != null)
                "备选" -> if (featured != null) {
                    val others = rows.filterNot { it.id() == featured.id() }.take(2)
                    if (others.isNotEmpty()) {
                        Text("也可以试试", Modifier.padding(top = 8.dp).semantics { heading() },
                            style = MaterialTheme.typography.titleMedium)
                        others.forEach { item -> Alternative(b, featured, item) }
                    }
                }
            }
        }
        if ("公告" !in sections && flags.optBoolean("showNotice") && b.cfg.s("announcement").isNotBlank())
            HomeNotice(b.cfg.s("announcement"))
        if (featured == null) EmptySelection(b)
        if (b.rank.s("ingredientHint").isNotBlank())
            Text(b.rank.s("ingredientHint"), color = Muted, style = MaterialTheme.typography.bodySmall)
        HorizontalDivider(Modifier.padding(top = 6.dp))
        ChoiceGroup {
            HomeLink(if (b.f.yesterday) "取消排除昨天" else "排除昨天", b) { b.go(Route.Yesterday) }
            HomeLink("重置本餐", b) { panel = HomePanel.Reset }
            HomeLink("回到当前餐次", b) { b.retryClock() }
        }
        Spacer(Modifier.height(8.dp))
    }
}

@Composable
private fun Conditions(b: Bites, edit: () -> Unit) {
    val f = b.f
    val effective = b.rank.o("effective")
    val budgetLabel = when (effective.s("budgetSource")) {
        "meal" -> "仅本餐"
        "profile" -> "常用预算"
        else -> "默认预算"
    }
    val fixed = b.me.o("profile").strings("avoids")
    val extra = buildList {
        if (f.light) add("清淡")
        if (effective.s("strictSource")=="profile") add("档案 · 完全不吃辣") else if (f.strict) add("仅确认不辣")
        if (f.yesterday) add("排除昨天已吃")
        if (f.exclude.isNotEmpty()) add("避" + f.exclude.joinToString("、"))
    }
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceVariant, RoundedCornerShape(18.dp))
        .padding(start = 14.dp, end = 9.dp, bottom = 11.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("本餐条件", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            HomeLink("调整条件", b, Icons.Outlined.Edit, action = edit)
        }
        ChoiceGroup {
            Text(effective.s("place").ifBlank { "不限地点" }, style = MaterialTheme.typography.bodyMedium)
            Text(effective.i("budget").toString() + " 元 · " + budgetLabel,
                style = MaterialTheme.typography.bodyMedium, color = Jade)
        }
        if (extra.isNotEmpty()) Text(extra.joinToString(" · "), color = Jade, style = MaterialTheme.typography.bodyMedium)
        if (fixed.isNotEmpty()) Text("长期避" + fixed.joinToString("、"),
            color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
        if (f.skipped.isNotEmpty()) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("已跳过 " + f.skipped.size + " 道", Modifier.weight(1f),
                color = Muted, style = MaterialTheme.typography.bodySmall)
            HomeLink("撤销跳过", b, Icons.AutoMirrored.Outlined.Undo) { b.undoSkip() }
        }
    }
}

@Composable
private fun HomeNotice(text: String) {
    Text(text, Modifier.fillMaxWidth().background(Mint, RoundedCornerShape(14.dp)).padding(12.dp),
        color = Jade, style = MaterialTheme.typography.bodyMedium)
}

@Composable
private fun HomeDish(b: Bites, item: J, large: Boolean) {
    val media = item.optJSONObject("media")
    val shown = b.cfg.o("flags").optBoolean("showImages") && b.cfg.s("imageMode") != "none" &&
        CloudApi.photoRef(media) != null
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(11.dp)) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(item.s("name"), Modifier.semantics { heading() },
                style = if (large) MaterialTheme.typography.titleLarge else MaterialTheme.typography.titleMedium)
            Text(item.money() + item.s("spec").let { if (it.isEmpty()) "" else " / $it" },
                color = Jade, style = if (large) MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleSmall)
            Text(item.location(), color = Ink, style = MaterialTheme.typography.bodyMedium)
        }
        if (shown) CloudPhoto(media, Modifier.size(if (large) 88.dp else 62.dp))
    }
    val time = Instant.ofEpochSecond(item.optLong("verifiedAt"))
        .atOffset(ZoneOffset.ofTotalSeconds(b.cfg.i("utcOffset") * 60)).format(DateTimeFormatter.ofPattern("HH:mm"))
    Text(item.s("period") + " · $time 核实", color = Muted, style = MaterialTheme.typography.bodySmall)
    if (b.cfg.o("flags").optBoolean("showReasons")) {
        val details = item.strings("reasons").filterNot { large && it in replacementLabels }
        if (details.isNotEmpty()) Text(details.joinToString(" · "), color = Jade, style = MaterialTheme.typography.bodySmall)
    }
}

private val replacementLabels = setOf("同窗口替换", "换到其他窗口", "窗口待核实")

@Composable
private fun Featured(b: Bites, item: J, chosen: Boolean) {
    val replacement = item.strings("reasons").firstOrNull { it in replacementLabels }
    val title = when {
        chosen -> "本餐已选"
        b.cfg.o("flags").optBoolean("showReasons") && replacement != null -> replacement
        else -> "本餐首选"
    }
    Column(Modifier.fillMaxWidth().border(1.dp, MaterialTheme.colorScheme.outlineVariant, RoundedCornerShape(20.dp))
        .padding(horizontal = 15.dp, vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(title, Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite },
                color = Jade, style = MaterialTheme.typography.titleSmall)
            if (chosen) HomeLink("取消选定", b) { b.clearChoice() }
            else HomeLink("换一批", b, Icons.Outlined.Refresh) { b.batch() }
        }
        HomeDish(b, item, true)
        Spacer(Modifier.height(1.dp))
        if (chosen) {
            Text("尚未记餐，吃过后再确认。", color = Muted, style = MaterialTheme.typography.bodySmall)
            Primary("确认吃过", Modifier.fillMaxWidth(), !b.busy) { b.go(Route.Eat, item) }
        } else {
            Primary("就吃这个", Modifier.fillMaxWidth(), !b.busy) { b.choose(item) }
        }
        Secondary("卖完了，换一道", Modifier.fillMaxWidth(), !b.busy) { b.skip(item) }
        val saved = item.id() in b.me.strings("favorites")
        val label = if (saved) "已收藏" else "收藏"
        val name = item.s("name")
        ChoiceGroup {
            HomeLink("详情", b, label = "$name · 详情") { b.go(Route.Detail, item) }
            HomeLink(label, b, if (saved) Icons.Outlined.Favorite else Icons.Outlined.FavoriteBorder,
                "$name · $label") { b.go(Route.Favorite, item) }
            HomeLink("避雷", b, label = "$name · 避雷") { b.go(Route.Block, item) }
        }
    }
}

@Composable
private fun Alternative(b: Bites, featured: J, item: J) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 4.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        HomeDish(b, item, false)
        val name = item.s("name")
        ChoiceGroup {
            HomeLink("详情", b, label = "$name · 详情") { b.go(Route.Detail, item) }
            HomeLink("比较", b, label = "与 $name 比较") { b.compare(featured, item) }
            HomeLink("选这道", b, label = "选 $name") { b.choose(item) }
        }
        HorizontalDivider()
    }
}


@Composable
private fun EmptySelection(b: Bites) {
    val state = b.rank.s("state")
    val reasons = b.rank.o("failures")
    val raised = b.rank.o("suggestion")
    Column(Modifier.fillMaxWidth().padding(vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Icon(Icons.Outlined.Info, null, Modifier.size(26.dp), tint = Jade)
        Text(b.rank.s("message").ifBlank { b.cfg.o("empty").s(state) },
            Modifier.semantics { liveRegion = LiveRegionMode.Polite }, style = MaterialTheme.typography.titleMedium)
        if (state == "filtered") {
            val detail = b.rank.strings("reasons").filter { reasons.i(it) > 0 }
            if (detail.isNotEmpty() && b.cfg.o("flags").optBoolean("showReasons"))
                Text(detail.joinToString("  ·  ") { it + " " + reasons.i(it) }, color = Muted,
                    style = MaterialTheme.typography.bodySmall)
            val budget = raised.i("budget")
            if (budget > b.rank.o("effective").i("budget")) {
                Text("提高预算可选 " + raised.s("name") + "（" + raised.money() + "），其他限制保持不变。",
                    style = MaterialTheme.typography.bodyMedium)
                Primary("调到 $budget 元", Modifier.fillMaxWidth(), !b.busy) {
                    b.change(b.f.copy(budget = budget, seen = emptySet(), action = "rank", previous = ""))
                }
            }
        }
        if (state == "exhausted") Primary("重新开始", Modifier.fillMaxWidth(), !b.busy) {
            b.change(b.f.copy(seen = emptySet(), action = "rank", previous = ""))
        }
        Secondary("查看参考菜单", Modifier.fillMaxWidth(), !b.busy) { b.go(Route.Discover) }
    }
}

@Composable
private fun FilterEditor(b: Bites, close: () -> Unit) {
    val initial = b.f
    val cfg = b.cfg
    val fixed = b.me.o("profile").strings("avoids")
    var draft by remember { mutableStateOf(initial) }
    var amount by remember { mutableStateOf(initial.budget?.toString().orEmpty()) }
    Column(Modifier.fillMaxSize().verticalScroll(remember { ScrollState(0) })
        .padding(horizontal = 18.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("调整条件", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
            HomeLink("取消", b, action = close)
        }
        ChoiceLabel("校区")
        ChoiceGroup {
            cfg.strings("campuses").forEach { site ->
                ChoicePill(site, draft.campus == site) {
                    if (site != draft.campus) draft = draft.copy(campus = site, place = null)
                }
            }
        }
        ChoiceLabel("餐次")
        ChoiceGroup {
            cfg.strings("periods").forEach { period ->
                ChoicePill(period, draft.period == period) { draft = draft.copy(period = period) }
            }
        }
        ChoiceLabel("本餐预算", "选定金额仅用于本餐，跟随默认会优先使用常用预算。")
        ChoiceBudget(cfg, amount, true) { amount = it }
        ChoiceLabel("口味要求")
        ChoiceGroup {
            if ("清淡" in cfg.strings("tags") || draft.light)
                ChoicePill("清淡", draft.light) { draft = draft.copy(light = !draft.light) }
            if ("不辣" in cfg.strings("tags") || draft.strict)
                ChoicePill("只看已确认不辣", draft.strict) { draft = draft.copy(strict = !draft.strict) }
        }
        ChoiceLabel("本餐忌口", cfg.s("ingredientHint"))
        if (fixed.isNotEmpty()) Text("长期避" + fixed.joinToString("、") + "，可在口味档案里调整。",
            style = MaterialTheme.typography.bodySmall, color = Jade)
        ChoiceGroup {
            (cfg.strings("allergens") + draft.exclude).distinct().forEach { label ->
                ChoicePill(label, label in draft.exclude || label in fixed, enabled = label !in fixed) {
                    draft = draft.copy(exclude = draft.exclude.toggleChoice(label))
                }
            }
        }
        ChoiceLabel("用餐地点")
        ChoicePlace(b.placesFor(draft.campus), draft.place, true) { draft = draft.copy(place = it) }
        if (draft.period != initial.period || draft.campus != initial.campus)
            HomeNotice("切换后会清空本餐的选定、跳过和已看列表，忌口将保留。")
        Primary("应用条件", Modifier.fillMaxWidth().padding(vertical = 12.dp), !b.busy && validAmount(amount)) {
            val want = draft.copy(budget = amount.toIntOrNull())
            if (want == initial) close() else {
                val switched = want.period != initial.period || want.campus != initial.campus
                b.change(want.copy(seen = emptySet(), action = "rank", previous = "",
                    skipped = if (switched) emptyList() else initial.skipped))
            }
        }
    }
}

@Composable
private fun ResetMeal(b: Bites, close: () -> Unit) {
    val temporary = b.f.exclude
    val fixed = b.me.o("profile").strings("avoids")
    Column(Modifier.fillMaxSize().verticalScroll(remember { ScrollState(0) }).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("重置本餐", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
        Text("预算和地点恢复默认，清空本餐选定、跳过、已看和其他临时要求。", color = Muted)
        if (fixed.isNotEmpty()) HomeNotice("长期忌口始终保留 · " + fixed.joinToString("、"))
        if (temporary.isNotEmpty()) Text("本餐忌口 · " + temporary.joinToString("、"),
            style = MaterialTheme.typography.titleMedium)
        Primary("保留本餐忌口并重置", Modifier.fillMaxWidth(), !b.busy) { b.resetScope() }
        if (temporary.isNotEmpty()) Secondary("移除本餐忌口并重置", Modifier.fillMaxWidth(), !b.busy) {
            b.change(MealScope(campus = b.f.campus, day = b.f.day, period = b.f.period))
        }
        HomeLink("取消", b, action = close)
    }
}
