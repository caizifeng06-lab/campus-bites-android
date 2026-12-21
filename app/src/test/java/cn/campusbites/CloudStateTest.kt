package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class CloudStateTest {
    private fun version(n:Int=9)=obj("catalog_version" to n,"media_version" to n,
        "config_version" to n,"schema_version" to 2)

    @Test fun versionIsAnIntegerNotATruncatedNumber(){
        for(key in pins+"schema_version"){
            val value=version()
            assertThrows(key,CloudError::class.java){
                checkPins(value,version().put(key,value.i(key)+0.25))
            }
        }
    }

    @Test fun replacingTheWholeSnapshotCannotResurrectAnOldMenu(){
        val state=Bites()
        fun accept(v:J,who:String="one",rev:Int=5,campus:String="A"){
            val next=Snapshot(v,MealScope(campus),obj("uid" to who,"revision" to rev),J(),emptyList())
            state.accept(next)
        }
        accept(version())
        for(key in pins){
            assertThrows(key,CloudError::class.java){accept(version(10).put(key,8))}
            assertEquals(9,state.cfg.i(key))
        }
        assertThrows(CloudError::class.java){accept(version(),rev=4)}
        assertThrows(CloudError::class.java){accept(version(),"other")}
        assertThrows(CloudError::class.java){accept(version(2),campus="B")}
        accept(version(10).put("config_version",2),campus="B")
        assertThrows(CloudError::class.java){accept(version(10).put("config_version",8))}
        state.logout()
        accept(version(1),"other",0)
    }
}
