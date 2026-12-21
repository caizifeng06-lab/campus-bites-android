package cn.campusbites

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "zh-rCN-w390dp-h844dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MealPageTest {
    @get:Rule val ui=createAndroidComposeRule<MainActivity>()
    private fun ready():AppState {
        val state=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20000){ !state.loading }
        ui.runOnIdle { state.clearPrivate() }
        return state
    }
    private fun tap(vararg choices:String) {
        choices.forEach { ui.onNodeWithText(it).performClick();ui.waitForIdle() }
    }

    @Test fun periodSwitchAndExplicitRelease() {
        val s=ready()
        ui.runOnIdle { s.set(Filters(budget=12,light=true,exclude=setOf("花生"),yesterday=true)) }
        tap("午餐","晚餐")
        assertEquals("晚餐",s.filters.period)
        assertEquals(setOf("花生"),s.filters.exclude)
        tap("晚餐","重置本餐条件","保留本餐忌口并重置")
        assertEquals(Filters(exclude=setOf("花生")),s.filters)
        tap("午餐","重置本餐条件","移除本餐忌口并重置")
        assertEquals(Filters(),s.filters)
    }

    @Test fun changingPreviewUpdatesTheActualChoice() {
        val s=ready()
        ui.runOnIdle { s.set(Filters(budget=12,light=true,exclude=setOf("花生"))) }
        tap("就吃这个","确认吃过","以后少油","预览就餐记录")
        ui.onNodeWithText("按当前目录预计首选 香菇滑鸡饭",substring=true).assertExists()
        tap("仅本餐避开")
        ui.onNodeWithText("按当前目录预计首选 菌菇汤面",substring=true).assertExists()
        tap("确认保存")
        assertEquals("04",s.ranking.top.first().item.id)
        assertTrue(s.filters.exclude.isEmpty())
    }

    @Test fun reportDrillDownRecomputesAfterDeletion() {
        val s=ready()
        ui.runOnIdle {
            val data=listOf(0,1,0,3,1,0).mapIndexed { i,index ->
                val food=demoMenu[index]
                Meal(offer=food.id,name=food.name,day=s.day.minusDays(i.toLong()).toString(),period="午餐",
                    source="教学样例",rating=if(i%2==0)"喜欢" else "一般",note=if(i%2==0)"刚刚好" else "太油")
            }
            s.save(s.me.copy(meals=data),false)
        }
        tap("记录","口味报表")
        ui.onNodeWithText("6 次").assertExists()
        ui.runOnIdle {
            val v=ui.activity.window.decorView
            val b=Bitmap.createBitmap(v.width,v.height,Bitmap.Config.ARGB_8888)
            v.draw(Canvas(b))
            val output=File("build/previews/report.png")
            output.parentFile?.mkdirs()
            output.outputStream().use{ b.compress(Bitmap.CompressFormat.PNG,100,it) }
        }
        tap("明确喜欢","类别分布","饭类")
        ui.onNodeWithText("饭类 · 3 条").assertExists()
        ui.onAllNodesWithText("番茄滑蛋饭")[0].performClick()
        ui.waitForIdle()
        ui.onNodeWithText("删除记录").performScrollTo().performClick()
        ui.waitForIdle()
        tap("确认删除")
        ui.onNodeWithText("饭类 · 2 条").assertExists()
        assertEquals(5,s.me.meals.size)
    }
}
