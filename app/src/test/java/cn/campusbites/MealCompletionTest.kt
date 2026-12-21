package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class MealCompletionTest {
    private fun meal(id:String)=obj("name" to "同款","id" to id)
    private val receipt=obj("requestId" to "test","revision" to 1,"resource" to "meals")
    private val person=obj("revision" to 2,"meals" to listOf(meal("second"),meal("first")))

    @Test fun lateReplyUsesOnlyAnExistingBoundId(){
        assertNull(MealCompletion.resolve("test",receipt,person))
        receipt.put("liveMealId","first")
        val resolved=MealCompletion.resolve("test",receipt,person)!!
        assertEquals("first",resolved.lookup(person)?.id())
        assertFalse(resolved.canUndo(person))
        assertNull(MealCompletion.resolve("other",receipt,person))
        assertNull(MealCompletion.resolve("test",receipt,person.put("meals",A())))
    }
    @Test fun reportedCurrentRevisionIsAStrictLowerBound(){
        receipt.put("result",meal("first"))
        for(value in listOf(3,1.5,0,"2")){
            assertNull(MealCompletion.resolve("test",receipt.put("currentRevision",value),person))
        }
        assertNotNull(MealCompletion.resolve("test",receipt.put("currentRevision",2),person))
        assertNull(MealCompletion.resolve("test",receipt,person.put("revision",2.5)))
    }
    @Test fun directReceiptCanOnlyUndoItsOwnRevision(){
        receipt.put("result",meal("first"))
        val current=person.put("revision",1)
        val saved=MealCompletion.resolve("test",receipt,current)!!
        assertTrue(saved.canUndo(current))
        assertFalse(saved.canUndo(current.put("revision",2)))
        assertNull(MealCompletion.resolve("test",receipt.put("revision",1.5),person))
    }
}
