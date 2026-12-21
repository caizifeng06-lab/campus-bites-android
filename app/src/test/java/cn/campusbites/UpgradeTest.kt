package cn.campusbites

import android.app.Application
import android.content.Context
import java.io.File
import java.nio.file.Files
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class UpgradeTest {
    private val app: Application get() = RuntimeEnvironment.getApplication()

    @Test fun cleanInstallDoesNotCreateDataOrRunAnUpgrade() {
        assertEquals(0, Upgrade.count(app))
        assertTrue(Upgrade.clear(app))
        assertFalse(File(app.dataDir,"shared_prefs/capsule-v2.xml").exists())
        assertFalse(File(app.dataDir,"shared_prefs/sync_versions.xml").exists())
    }

    @Test fun cancellationLeavesEveryLegacyFileUntouchedAndRetryCompletesPartialCleanup() {
        val prefs = app.getSharedPreferences("capsule-v2",Context.MODE_PRIVATE)
        assertTrue(prefs.edit().putString("me:@guest","SYNTHETIC_ONLY").commit())
        val sync = app.getSharedPreferences("sync_versions",Context.MODE_PRIVATE)
        assertTrue(sync.edit().putString("binding:fixture","SYNTHETIC_ONLY").commit())
        val temp = File(app.filesDir,"public-menu-123.tmp")
        val cache = File(app.filesDir,"public-menu-v1-abc.json")
        val image = File(app.cacheDir,"image_cache/nested/fixture.jpg")
        val other = File(app.filesDir,"framework-resource")
        for (f in listOf(temp,cache,image,other)) {
            f.parentFile?.mkdirs()
            f.writeText("SYNTHETIC_ONLY")
        }
        assertEquals(5,Upgrade.count(app))
        assertEquals(5,Upgrade.count(app))
        assertEquals("SYNTHETIC_ONLY",prefs.getString("me:@guest",""))
        assertEquals("SYNTHETIC_ONLY",cache.readText())
        assertTrue(temp.delete())
        assertEquals(4,Upgrade.count(app))
        assertTrue(Upgrade.clear(app))
        assertEquals(0,Upgrade.count(app))
        for (f in listOf(cache,temp,image)) assertFalse(f.exists())
        assertEquals("SYNTHETIC_ONLY",other.readText())
        assertTrue(Upgrade.clear(app))
    }

    @Test fun brokenMetadataAndHardLinksCannotEraseUnrelatedFiles() {
        val own = File(app.dataDir,"shared_prefs/sync_versions.xml.bak")
        own.parentFile?.mkdirs()
        own.writeText("broken metadata")
        assertEquals(1,Upgrade.count(app))
        assertTrue(Upgrade.clear(app))
        assertFalse(own.exists())
        val unrelated = File(app.filesDir,"keep").also { it.writeText("preserve") }
        val link = File(app.cacheDir,"public-menu-999.tmp")
        Files.createLink(link.toPath(),unrelated.toPath())
        assertTrue(Files.isSameFile(unrelated.toPath(),link.toPath()))
        assertTrue(Upgrade.clear(app))
        assertFalse(Files.exists(link.toPath(), java.nio.file.LinkOption.NOFOLLOW_LINKS))
        assertEquals("preserve",unrelated.readText())
    }
}
