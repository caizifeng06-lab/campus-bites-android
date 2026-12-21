package cn.campusbites

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import org.junit.*
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "zh-rCN-w390dp-h844dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class DeviceTest {
    @get:Rule val ui=createAndroidComposeRule<MainActivity>()
    @Before fun cleanUser() {
        ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java].clearPrivate() }
        ui.waitForIdle()
    }
    private fun click(name:String) {ui.onNodeWithText(name).performClick();ui.waitForIdle()}
    private fun shot(name:String) {
        ui.waitForIdle()
        ui.runOnIdle {
            val v=ui.activity.window.decorView
            val b=Bitmap.createBitmap(v.width,v.height,Bitmap.Config.ARGB_8888)
            v.draw(Canvas(b))
            val output=File("build/previews/$name.png")
            output.parentFile?.mkdirs()
            output.outputStream().use{b.compress(Bitmap.CompressFormat.PNG,100,it)}
        }
    }
    @Test fun launchAndExplore() {
        val state=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20000) { !state.loading }
        check(state.base.count{it.kind=="校内"}==325)
        check(state.base.count{it.kind=="周边"}==220)
        ui.onNodeWithText("番茄滑蛋饭").assertExists()
        shot("home")
        click("发现");ui.onNodeWithText("全部食堂").assertIsDisplayed();shot("campus")
        click("周边商家");shot("nearby")
        click("记录");shot("journal")
        click("我的");shot("profile")
    }

    @Test fun photoCoverageAndFallbacks() {
        val s=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20000){ !s.loading }
        val rows=s.menu.filterNot { it.demo }
        val refs=rows.mapNotNull { (it.visual() as? Visual.Reference)?.credit }
        Assert.assertEquals(116,refs.size)
        Assert.assertEquals(90,refs.distinctBy { it.res }.size)
        Assert.assertEquals(7,rows.count { it.visual() is Visual.Illustration })
        Assert.assertEquals(422,rows.count { it.visual()==null })
        Assert.assertTrue(demoMenu.all { it.visual() is Visual.Illustration })
        val resources=ui.activity.resources
        for(visual in s.menu.mapNotNull { it.visual() }.distinct()) {
            Assert.assertNotNull(loadPhoto(resources,visual))
        }
        for(ref in refs) {
            check(ref.source.startsWith("https://commons.wikimedia.org/") && ref.terms.startsWith("https://"))
            check(ref.author.isNotBlank() && ref.license.isNotBlank())
        }
        fun dish(name:String)=rows.first { it.name==name }
        val egg=dish("煮鸡蛋")
        check(egg.visual() is Visual.Reference && egg.visual()!=dish("煎蛋").visual())
        check(egg.copy(price=2.5).visual()==egg.visual())
        for(item in listOf(egg.copy(place="新店"),egg.copy(stall="新窗口"),egg.copy(spec="双份"),
            egg.copy(url="",art=3),dish("番茄鸡蛋粿条"),demoMenu.first().copy(name="同名误用"))) {
            Assert.assertNull(item.visual())
        }
        Assert.assertNull(loadPhoto(resources,Visual.Illustration(34)))
        Assert.assertNull(loadPhoto(resources,Visual.Reference(refs.first().copy(res=0))))
        click("发现")
        click("牛肉炒河粉")
        ui.onNodeWithText("同款参考 · 非本店实拍").assertExists()
        ui.onNodeWithText("摄影　Andy Li ↗").assertExists()
        ui.onNodeWithText("CC0 ↗").assertExists()
        ui.onNodeWithContentDescription("关闭").performClick()
        ui.onNode(hasSetTextAction()).performTextInput("番茄鸡蛋粿条")
        ui.onNodeWithText("暂无照片").assertIsDisplayed()
        shot("missing")
        click("只看照片")
        ui.onNodeWithText("暂无照片").assertDoesNotExist()
        click("清空条件")
        click("只看照片")
        ui.onNodeWithText("牛肉炒河粉").assertIsDisplayed()
        ui.onNodeWithText("AI 示意").assertDoesNotExist()
        click("周边商家")
        ui.onNodeWithText("棒棒鸡").assertIsDisplayed()
    }

    @Test fun fourTabOverview() {
        val s=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20000){ !s.loading }
        val w=312
        val h=ui.runOnIdle { ui.activity.window.decorView.let { it.height*w/it.width } }
        val overview=Bitmap.createBitmap(w*4+5*12,h+24,Bitmap.Config.ARGB_8888)
        val canvas=Canvas(overview)
        canvas.drawColor(0xffe8eeec.toInt())
        for((i,label) in listOf("选餐","发现","记录","我的").withIndex()){
            if(i==2) ui.runOnIdle {
                val meals=listOf(1,0,2).mapIndexed { n,k ->
                    val o=demoMenu[k]
                    Meal(offer=o.id,name=o.name,location=o.location,day=s.day.toString(),
                        period=listOf("晚餐","午餐","早餐")[n],price=o.price,source="教学样例",
                        rating=listOf("喜欢","喜欢","一般")[n],note=listOf("刚刚好","","太辣")[n])
                }
                s.save(s.me.copy(meals=meals,profile=Profile(budget=15,likes=setOf("清淡","家常"))),false)
            }
            click(label)
            ui.runOnIdle {
                val v=ui.activity.window.decorView
                canvas.save()
                canvas.translate((12+i*(w+12)).toFloat(),12f)
                canvas.clipRect(0,0,w,h)
                val scale=w.toFloat()/v.width
                canvas.scale(scale,scale)
                v.draw(canvas)
                canvas.restore()
            }
        }
        val output=File("build/previews/overview.png")
        output.parentFile?.mkdirs()
        output.outputStream().use {overview.compress(Bitmap.CompressFormat.PNG,100,it)}
        check(s.me.meals.size==3)
    }

    @Test fun privateSpacesAndRecovery() {
        ui.runOnIdle {
            val s=ViewModelProvider(ui.activity)[AppState::class.java]
            s.star(demoMenu[0])
            s.switchAccount("student_a",false)
            s.clearPrivate()
            check(s.me.favorites.isEmpty())
            s.save(s.me.copy(profile=Profile(budget=20,avoids=setOf("花生")),favorites=setOf("02")))
            val saved=s.exportPrivate()
            s.switchAccount("student_b",false)
            s.clearPrivate()
            check(s.me.profile.budget==null && s.me.favorites.isEmpty())
            s.switchAccount("student_a",false)
            check(s.me.profile.budget==20 && s.me.favorites.single()=="02")
            s.clearPrivate()
            check(s.importPrivate(saved) && s.me.profile.budget==20)
            check(!s.importPrivate("{}") && s.me.favorites.single()=="02")
            s.switchAccount(null,false)
            check(s.me.favorites.single()=="01")
            val fresh=AppState(ui.activity.application)
            check(fresh.currentUser==null && fresh.me.favorites==setOf("01")) {
                "Fresh app failed to load guest preferences. Same application: " + (s.getApplication<android.app.Application>()===ui.activity.application)+
                " / Keys "+ui.activity.application.getSharedPreferences("capsule-v2",0).all.keys+" / Guest "+fresh.me.favorites
            }
            fresh.switchAccount("student_a",false)
            check(fresh.me.profile.avoids==setOf("花生"))
        }
    }
    @Test fun compareAndReview(){
        val s=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20000) { !s.loading }
        click("发现");click("牛肉炒河粉");click("加入对比")
        click("咖喱鸡盖浇饭");click("查看对比")
        ui.onNodeWithText("菜品对比").assertIsDisplayed()
        click("结束对比")
        check(s.comparison.isEmpty() && s.me.meals.isEmpty())
        click("咖喱鸡盖浇饭");click("提交纠错")
        ui.onAllNodes(hasSetTextAction()).onLast().performTextInput("测试现场价牌")
        click("提交审核")
        val request=s.directory.changes.single()
        fun row()=s.menu.first{it.id==request.item.id}
        check(row().revision==0)
        click("我的");click("维护小组")
        ui.onNodeWithText("采纳").assertDoesNotExist()
        ui.runOnIdle { s.switchAccount("review_test",true) }
        click("加入本机维护组")
        ui.onAllNodes(hasSetTextAction()).onLast().performTextInput("已核对")
        click("采纳")
        ui.runOnIdle {
            check(row().revision==1 && row().valid(s.day.toString(),s.filters.period))
            s.set(s.filters.copy(demo=false))
            check(s.ranking.top.single().item.id==request.item.id)
            val fresh=AppState(ui.activity.application)
            check(fresh.directory.changes.single().reviewer=="review_test")
        }
    }

    @Test fun discoverySearchAndPriceFilter(){
        val s=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20000){!s.loading}
        click("发现")
        ui.onNode(hasSetTextAction()).performTextInput("咖喱鸡盖浇饭")
        ui.onNodeWithText("¥15").assertExists()
        click("价格");click("10元内")
        ui.onNodeWithText("清空条件").assertExists()
        click("清空条件")
        click("周边商家");click("综合");click("外卖线索")
        ui.onNodeWithText("10 处",substring=true).assertExists()
    }
    @Test fun profileAndManualEntries() {
        click("我的");click("编辑");click("花生");click("保存档案")
        val s=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        check("花生" in s.me.profile.avoids)
        click("记录")
        ui.onNodeWithContentDescription("新建记录").performClick()
        ui.onAllNodes(hasSetTextAction())[0].performTextInput("手填粥")
        click("预览就餐记录")
        check(s.me.meals.isEmpty())
        click("确认保存");check(s.me.meals.single().name=="手填粥")
        click("手填粥");click("删除记录");click("确认删除")
        check(s.me.meals.isEmpty())
        click("撤销");check(s.me.meals.size==1)
    }

    @Test fun replaceAndRecover() {
        click("口味")
        click("只看清淡");click("花生");click("应用本餐条件")
        click("卖完了，换一道")
        ui.onNodeWithText("香菇滑鸡饭").assertExists()
        click("15元以内");click("12元")
        ui.onNodeWithText("没有符合条件的菜").assertExists()
        shot("empty")
        click("撤销跳过")
        click("就吃这个")
        val state=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        check(state.me.meals.isEmpty())
        click("确认吃过");click("喜欢");click("太油");click("以后少油")
        click("预览就餐记录");click("确认保存")
        check(state.me.meals.size==1 && state.me.lessOil)
        click("记录");shot("journal-after")
        ui.activityRule.scenario.recreate()
        val restored=ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        check(restored.me.meals.size==1 && restored.me.lessOil)
    }
}
