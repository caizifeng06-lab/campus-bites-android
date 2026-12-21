package cn.campusbites

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class RecallPhotoTestLayout {
    @get:Rule val ui = createComposeRule()

    @Test fun scrollComposesOnlyVisiblePhotosAndPreservesTheImageSlot() {
        ui.setContent {
            Column(Modifier.height(120.dp).verticalScroll(rememberScrollState())) {
                Text("第一餐")
                VisibleThumbnail(76.dp) { Text("图片甲") }
                Spacer(Modifier.height(400.dp))
                VisibleThumbnail(76.dp) { Text("图片乙") }
                Text("第二餐")
            }
        }
        ui.onNodeWithText("图片甲").assertIsDisplayed()
        ui.onNodeWithText("图片乙").assertDoesNotExist()
        ui.onNodeWithText("第二餐").performScrollTo()
        ui.onNodeWithText("图片乙").assertIsDisplayed()
        ui.onNodeWithText("图片甲").assertDoesNotExist()
        ui.onNodeWithText("第一餐").performScrollTo()
        ui.onNodeWithText("图片甲").assertIsDisplayed()
    }
}
