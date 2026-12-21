package cn.campusbites

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val pine = Color(0xFF15483D)
private val paper = Color(0xFFF8F6EF)
private val mint = Color(0xFFD2F0D8)
private val orange = Color(0xFFFFBB60)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = pine, secondaryContainer = mint,
                onSecondaryContainer = pine, background = paper, onBackground = pine)) { MealScreen() }
        }
    }
}

@Composable
private fun MealScreen() {
    var budget by rememberSaveable { mutableIntStateOf(15) }
    var light by rememberSaveable { mutableStateOf(false) }
    var avoid by rememberSaveable { mutableStateOf(false) }
    var excluded by rememberSaveable { mutableStateOf(arrayListOf<String>()) }
    var chosen by rememberSaveable { mutableStateOf<String?>(null) }
    val last = sample.find { it.id == excluded.lastOrNull() }
    val q = Request(budget, light, avoid, excluded.toSet(), last?.stall)
    val menu = select(sample, q)
    val featured = menu.find { it.id == chosen } ?: menu.firstOrNull()
    val scroll = rememberScrollState()
    Column(Modifier.fillMaxSize().background(paper).safeDrawingPadding()
        .verticalScroll(scroll).padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("食间", fontWeight = FontWeight.Black, fontSize = 24.sp, color = pine)
            Spacer(Modifier.weight(1f))
            Text("一食堂   /   演示菜单", color = pine, fontSize = 14.sp)
        }
        Text("这顿想吃什么？", fontSize = 29.sp, fontWeight = FontWeight.Bold, color = pine)
        Text("每餐预算", color = pine, fontWeight = FontWeight.Medium)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            for (value in listOf(12, 15, 20)) {
                val active = value == budget
                Button(onClick = { budget = value; chosen = null }, modifier = Modifier.weight(1f),
                    colors = ButtonDefaults.buttonColors(containerColor = if (active) pine else Color.White,
                        contentColor = if (active) Color.White else pine)) { Text("¥$value") }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            FilterChip(light, { light = !light; chosen = null }, { Text(if (light) "✓ 清淡" else "只看清淡") })
            FilterChip(avoid, { avoid = !avoid; chosen = null }, { Text(if (avoid) "✓ 避开花生" else "避开花生") })
        }
        if (last != null) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("本餐已跳过 " + last.name, Modifier.weight(1f), fontSize = 14.sp, color = pine)
                TextButton(onClick = { excluded = ArrayList(excluded.dropLast(1)); chosen = last.id }) { Text("撤销") }
            }
        }
        Column(Modifier.fillMaxWidth().background(pine, RoundedCornerShape(26.dp)).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (featured == null) {
                Text("没有符合条件的菜", color = Color.White, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                Text("当前预算和口味下已无其他候选。可撤销跳过或手动调整预算。", color = mint)
            } else {
                val dish = featured
                val label = when {
                    chosen == dish.id -> "本餐选择"
                    last == null -> "首选"
                    last.stall == dish.stall -> "同窗口替换"
                    else -> "换个窗口"
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("$label   /   ${dish.stall} 号窗口", color = mint, fontSize = 14.sp)
                        Spacer(Modifier.height(9.dp))
                        Text(dish.name, fontWeight = FontWeight.Bold, fontSize = 24.sp, color = Color.White)
                    }
                    Canvas(Modifier.size(64.dp)) {
                        val u = size.width / 100f
                        drawCircle(mint, 48*u)
                        drawCircle(pine, 39*u, style = Stroke(1.6f*u))
                        drawCircle(orange, 20*u, Offset(40*u, 40*u))
                        drawCircle(Color.White, 15*u, Offset(58*u, 64*u))
                        drawOval(pine, Offset(57*u, 25*u), Size(16*u, 27*u))
                        drawOval(pine, Offset(24*u, 60*u), Size(19*u, 10*u))
                    }
                }
                Text("¥${dish.price}   ·   预算内还剩 ${budget - requireNotNull(dish.price)} 元", color = Color.White)
                val tag = if (dish.light) "清淡" else "浓味"
                val ingredient = when (dish.peanut) { true -> "含花生"; false -> "样例标注不含花生"; null -> "花生信息未知" }
                Text("$tag   ·   $ingredient", fontSize = 13.sp, color = mint)
                Button(onClick = { excluded = ArrayList(excluded + dish.id); chosen = null },
                    colors = ButtonDefaults.buttonColors(containerColor = orange, contentColor = Color(0xFF33240E)),
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                    Text("卖完了，帮我换一道", fontWeight = FontWeight.Bold)
                }
            }
        }
        if (menu.size > 1) Text("其他选择", color = pine, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        menu.filter { it.id != featured?.id }.forEach { dish ->
            Row(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(16.dp))
                .clickable { chosen = dish.id }.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("${dish.stall} 号", color = pine, fontSize = 13.sp)
                Spacer(Modifier.width(14.dp))
                Text(dish.name, Modifier.weight(1f), fontWeight = FontWeight.Medium)
                Text("¥${dish.price}    ›", color = pine)
            }
        }
        Text("虚构样例 · 仅演示选餐规则。跳过只影响本餐，不更新窗口库存。实际配料和供应请向窗口核实。",
            color = Color(0xFF57635A), fontSize = 13.sp, lineHeight = 20.sp)
        TextButton(onClick = { excluded = arrayListOf(); chosen = null; light = false; avoid = false; budget = 15 }) {
            Text("重置本餐")
        }
    }
}
