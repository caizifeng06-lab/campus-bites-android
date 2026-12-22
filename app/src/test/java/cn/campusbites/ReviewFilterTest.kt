package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.util.UUID

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class ReviewFilterTest {
    @Test fun noPreviewRequestOutsideTheActiveApp(){
        val b=Bites()
        val error=assertThrows(CloudError::class.java){
            kotlinx.coroutines.runBlocking{ b.reviewPreview("place","invalid") }
        }
        assertEquals("superseded",error.code)
    }

    private val place=UUID.randomUUID().toString()
    private val id=UUID.randomUUID().toString()
    @Test fun restoringReviewPhotosChecksPlaceSpecAndCampusEvenForKnownIds(){
        val target=obj("id" to id,"campus" to "粤海","name" to "炒粉","placeId" to place,"spec" to "单份")
        assertTrue(sameReviewedDish(target,J(target.toString())))
        for(k in listOf("id","placeId","name","campus","spec")){
            assertFalse(k,sameReviewedDish(target,J(target.toString()).put(k,"不同")))
        }
        assertFalse(sameReviewedDish(J(),J()))
    }

    private fun response()=obj("target" to obj("kind" to "place","name" to "一食堂",
        "campus" to "粤海","id" to place),"sort" to "recent","hasText" to true,
        "rating_version" to 3,"preview" to false,"mineVisible" to false,"mine" to null,
        "summary" to obj("count" to 6),"next" to "001.2",
        "items" to listOf(obj("id" to id,"stars" to 4,"at" to 1000,"mine" to false,
            "comment" to "分量足","status" to "visible","revision" to 2)))

    @Test fun listCursorsBelongToTheTargetSortAndFilter(){
        val first=checkedReviewFilter(response(),"recent",true)
        val url=reviewListPath("place",place,"recent",true,first)
        assertTrue(url.startsWith("/v2/reviews/place/$place?"))
        assertTrue(url.contains("hasText=true"))
        assertTrue(url.contains("cursor=001.2"))
        assertFalse(reviewListPath("place",place,"low",false).contains("cursor"))
        assertThrows(CloudError::class.java){reviewListPath("place",place,"related",true,first)}
        assertThrows(CloudError::class.java){reviewListPath("place",place,"recent",false,first)}
        assertThrows(CloudError::class.java){reviewListPath("offer",id,"recent",true,first)}
        assertThrows(CloudError::class.java){checkedReviewFilter(response(),"related",true)}
        assertThrows(CloudError::class.java){checkedReviewFilter(response(),"recent",false)}
        assertThrows(CloudError::class.java){checkedReviewFilter(response(),"recent",true,first)}
        assertThrows(CloudError::class.java){checkedReviewFilter(response().put("preview",true),"recent",true)}
        val stale=response().apply{rows()[0].put("comment","　 ")}
        assertThrows(CloudError::class.java){checkedReviewFilter(stale,"recent",true)}
    }

    @Test fun previewRequiresExactlyTheRequestedObjectAndOtherPublicText(){
        fun preview()=response().put("preview",true).put("next","")
        fun read(data:J)=checkedReviewPreview(data,"place",place)
        assertEquals(id,read(preview()).rows().single().id())
        val onlyMe=preview().put("mineVisible",true).put("items",A()).put("summary",obj("count" to 1))
        assertTrue(read(onlyMe).optBoolean("mineVisible"))
        assertThrows(CloudError::class.java){read(response())}
        assertThrows(CloudError::class.java){read(preview().put("mine",obj("comment" to "个人资料")))}
        assertThrows(CloudError::class.java){read(preview().apply{rows()[0].put("mine",true)})}
        assertThrows(CloudError::class.java){read(preview().apply{rows()[0].put("status","hidden")})}
        assertThrows(CloudError::class.java){read(preview().apply{rows()[0].put("comment"," ")})}
        assertThrows(CloudError::class.java){read(preview().apply{o("target").put("id",id)})}
        assertThrows(CloudError::class.java){read(preview().apply{rows()[0].put("uid","private")})}
        assertThrows(CloudError::class.java){read(preview().put("summary",obj("count" to 0)))}
        assertThrows(CloudError::class.java){read(preview().put("next","001.2"))}
    }
}
