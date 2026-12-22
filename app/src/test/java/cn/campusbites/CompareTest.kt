package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class CompareTest{
    private fun dish(id:String,price:Int)=obj("id" to id,"priceCents" to price,"name" to "饭",
        "spec" to "份","status" to "供应","revision" to 1,"expiresAt" to 11,
        "supplyState" to "verified")
    @Test fun signedDifferenceIsCheckedInCentsOnVerifiedEqualPortions(){
        val a=dish("a",1001)
        val b=dish("b",1109)
        assertTrue(validDifference(listOf(a,b),-108,10))
        assertFalse(validDifference(listOf(a,b),108,10))
        assertFalse(validDifference(listOf(a,b),-108.1,10))
        assertFalse(validDifference(listOf(a,b),-108,11))
        assertTrue(validDifference(listOf(a,b),J.NULL,11))
        b.put("spec","大份")
        assertFalse(validDifference(listOf(a,b),-108,10))
        assertTrue(validDifference(listOf(a,b),J.NULL,10))
        b.put("spec","份").put("status","售罄")
        assertFalse(validDifference(listOf(a,b),-108,10))
    }
    @Test fun detailReasonMustBeBoundToTheSameOfferAndRevision(){
        val a=dish("a",1001)
        val valid=obj("id" to "a","revision" to 1,"matches" to false,"matchReason" to "忌口冲突或配料未知")
        for((key,bad) in listOf("id" to "b","revision" to 1.1,"revision" to 2,"matches" to "true","matchReason" to "")){
            assertThrows(CloudError::class.java){a.acceptMatch(J(valid.toString()).put(key,bad))}
        }
        a.acceptMatch(valid)
        assertFalse(a.optBoolean("matches",true))
        assertEquals("忌口冲突或配料未知",a.s("matchReason"))
    }
}
