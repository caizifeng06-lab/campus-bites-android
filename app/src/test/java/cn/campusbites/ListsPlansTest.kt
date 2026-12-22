package cn.campusbites

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35],qualifiers="zh-rCN-w411dp-h914dp-xxhdpi")
class ListsPlansTest {
    @get:Rule val ui=createComposeRule()

    @Test fun acceptOnlyMatchingLinksAndShortCodes(){
        val code="0123456789ABCDEF"
        assertEquals(code,collectionCode("lists",code.lowercase()))
        assertEquals(code,collectionCode("lists","campusbites://open/lists/"+code))
        for (bad in listOf(code+"X","campusbites://open/plans/"+code,"https://example.org/"+code,"")){
            assertNull(collectionCode("lists",bad))
        }
    }
    @Test fun noNotesInShareRequestAndOrderedCopies(){
        val rows=listOf(obj("kind" to "offer","id" to "a","note" to "私密"),obj("kind" to "window","id" to "b"))
        val doc=obj("id" to "abc","title" to "A","campus" to "粤海","revision" to 2,"entries" to rows)
        val request=collectionSelection(doc,false,setOf(1),setOf(0),7)
        assertEquals("[1]",request.getJSONArray("selected").toString())
        assertEquals(0,request.getJSONArray("notes").length())
        assertFalse(request.toString().contains("私密"))
        assertEquals("b",moveEntry(rows,1,-1).first().id())
        assertEquals("a",rows.first().id())
    }
    @Test fun privateByDefaultThenOptInToNote(){
        val draft=obj("title" to "午餐","campus" to "粤海","revision" to 1,"id" to "abc",
            "entries" to listOf(obj("name" to "河粉","note" to "少辣","kind" to "offer")))
        var got:J?=null
        ui.setContent { MealTheme {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                ShareChooser(draft,false,true){got=it}
            }
        } }
        ui.onNodeWithText("预览公开内容").assertIsNotEnabled()
        ui.onNodeWithText("河粉").performScrollTo().performClick()
        ui.onNodeWithText("公开这条备注").assertIsOff()
        ui.onNodeWithText("预览公开内容").performScrollTo().assertIsDisplayed().assertIsEnabled().performClick()
        ui.runOnIdle {
            assertEquals("[0]",got!!.getJSONArray("selected").toString())
            assertEquals(0,got!!.getJSONArray("notes").length())
            got=null
        }
        ui.onNodeWithText("公开这条备注").performScrollTo().performClick()
        ui.onNodeWithText("公开这条备注").assertIsOn()
        ui.onNodeWithText("预览公开内容").performScrollTo().assertIsDisplayed().assertIsEnabled().performClick()
        ui.runOnIdle { assertEquals("[0]",got!!.getJSONArray("notes").toString()) }
    }
    @Test fun menuProjectionRespectsLocksAndNeverPersistsServerFields(){
        val doc=obj("dayBudget" to "28","campus" to "粤海","day" to "2026-12-21","title" to "菜单",
            "slots" to listOf(obj("period" to "午餐","offer" to "a","locked" to true,"detail" to obj("priceCents" to 1200)),
                obj("period" to "晚餐","budget" to "14","manual" to "番茄","suggestion" to obj("name" to "豆浆"))))
        val clean=planPayload(clearUnlocked(doc))
        assertFalse(clean.toString().contains("detail"))
        assertFalse(clean.toString().contains("suggestion"))
        assertEquals(28,clean.getInt("dayBudget"))
        assertEquals("a",clean.rows("slots").first().s("offer"))
        assertTrue(clean.rows("slots").first().getBoolean("locked"))
        assertEquals(14,clean.rows("slots").last().getInt("budget"))
        assertEquals("",clean.rows("slots").last().s("manual"))
        assertEquals("番茄",doc.rows("slots").last().s("manual"))
    }
}
