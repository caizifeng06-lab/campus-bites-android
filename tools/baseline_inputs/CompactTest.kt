package cn.campusbites

import android.graphics.Bitmap
import android.graphics.Canvas
import java.io.File
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "zh-rCN-w320dp-h640dp-xhdpi")
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class CompactTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()
    private lateinit var state: AppState

    @Before fun prepare() {
        state = ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20_000) { !state.loading }
        ui.runOnIdle { state.clearPrivate() }
    }

    private fun click(vararg labels: String) {
        for (label in labels) {
            ui.onNodeWithText(label).performClick()
            ui.waitForIdle()
        }
    }

    private fun closeDetail() {
        ui.onNodeWithContentDescription("关闭").performClick()
        ui.waitForIdle()
    }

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
    @Test fun compact() {
        shot("compact")
        click("发现")
        shot("compact-discover")
        click("我的")
        shot("compact-profile")
        ui.onNodeWithText("账号与同步").performScrollTo().performClick(); ui.waitForIdle();println("modal="+state.modal)
        ui.onNodeWithText("首次注册",substring=true).assertExists()
    }
}

