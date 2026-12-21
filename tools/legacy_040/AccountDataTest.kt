package cn.campusbites

import android.content.Context
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.encodeToString
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.net.NoRouteToHostException
import java.net.SocketTimeoutException

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AccountDataTest {
    private val local = "http://10.0.2.2:8765/v1/"
    private val cloud = "https://example.invalid/v1/"
    private fun auth(endpoint:String = cloud, uid:String = "a", expires:Long = Long.MAX_VALUE) =
        SyncSession("student", uid.repeat(32), false, "fixture", 0L, expires, endpoint)
    private val context get() = RuntimeEnvironment.getApplication()
    private val meal = Meal(name="示例", day="2026-01-01", period="午餐", offer="01", comment="清淡")
    private val history = History(meal.day,meal.period,listOf("01","02"),"01")
    private val copy = Personal(profile=Profile(avoids=setOf("花生")), favorites=setOf("01"),
        blocked=setOf("02"), meals=listOf(meal), history=listOf(history))

    @Test fun sameNameAcrossTargetsHasIndependentLocalRowsAndVersions() {
        val storage = context.getSharedPreferences("capsule-v2",Context.MODE_PRIVATE)
        val first = auth(local)
        val second = auth(cloud, "b")
        val third = auth(cloud, "c")
        val metadata = SyncMetadata(context)
        metadata.bind(first)
        val text = codec.encodeToString(copy)
        val key = accountDataKey("student", first)
        storage.edit().putString(key,text).apply()
        metadata.applied(first,2L,text)
        metadata.bind(second)
        assertNull(storage.getString(accountDataKey("student",second),null))
        assertEquals(0L,second.appliedRevision)
        assertEquals("identity_changed", (runCatching { metadata.bind(third) }.exceptionOrNull() as SyncError).code)
        val again = auth(local)
        metadata.bind(again)
        assertEquals(2L,again.appliedRevision)
        assertEquals(text,storage.getString(accountDataKey("student",again),null))
        assertEquals("me:@guest",accountDataKey(null,first))
        assertNotEquals(key,accountDataKey("student",null))
        assertNotEquals(key,accountDataKey("student",auth(cloud)))
        assertNotEquals("me:student",key)
    }

    @Test fun requestReplayDependsOnEnvironmentAccountOperationVersionAndContent() {
        val original = mutationId(auth(),1L,"x")
        assertEquals(original,mutationId(auth(),1L,"x"))
        assertNotEquals(original,mutationId(auth(local),1L,"x"))
        assertNotEquals(original,mutationId(auth(cloud,"b"),1L,"x"))
        assertNotEquals(original,mutationId(auth(),2L,"x"))
        assertNotEquals(original,mutationId(auth(),1L,"y"))
        assertNotEquals(original,mutationId(auth(),1L,null))
    }

    @Test fun legacyCopiesRequireVerifiedIdentityAndAreNeverAutoCopied() {
        val storage = context.getSharedPreferences("capsule-v2",Context.MODE_PRIVATE)
        val legacy = codec.encodeToString(copy)
        storage.edit().putString("me:student",legacy).apply()
        val metadata = SyncMetadata(context)
        val session = auth()
        metadata.bind(session)
        assertEquals(LegacyCopy.UNVERIFIED,metadata.legacy(session))
        assertTrue(runCatching { metadata.legacyData(session) }.isFailure)
        val versions = context.getSharedPreferences("sync_versions",Context.MODE_PRIVATE)
        versions.edit().putString("owner_student",auth(local,"b").uid).apply()
        assertTrue(runCatching { metadata.legacyData(session) }.isFailure)
        versions.edit().putString("owner_student",session.uid).apply()
        assertEquals(LegacyCopy.MATCHED,metadata.legacy(session))
        assertEquals(legacy,metadata.legacyData(session))
        assertFalse(storage.contains(accountDataKey(session.user,session)))
        metadata.reviewed(session)
        assertEquals(LegacyCopy.NONE,metadata.legacy(session))
        assertEquals(legacy,storage.getString("me:student",null))
    }

    @Test fun dirtyStateCoversAllSnapshotFieldsAndChangesBack() {
        val session = auth()
        val raw = codec.encodeToString(copy)
        assertTrue(backupStatus(session,raw).contains("待备份"))
        SyncMetadata(context).applied(session,3L,raw)
        assertFalse(backupStatus(session,raw).contains("待备份"))
        val changes = listOf(copy.copy(favorites=emptySet()),copy.copy(blocked=emptySet()),
            copy.copy(meals=emptyList()),copy.put(meal.copy(comment="改变")),copy.copy(profile=Profile()),
            copy.put(meal.copy(action="以后少油")),copy.copy(history=emptyList()))
        changes.forEach { assertTrue(backupStatus(session,codec.encodeToString(it)).contains("待备份")) }
        assertEquals(copy,parsePersonal(raw))
        session.remoteRevision = 4L
        assertTrue(backupStatus(session,raw).contains("版本不同"))
    }

    @Test fun strictSnapshotValidationRejectsUnsupportedAndInconsistentData() {
        val invalid = listOf(copy.copy(version=2),copy.copy(profile=Profile(budget=0)),
            copy.copy(meals=listOf(meal,meal)), copy.put(meal.copy(action="未知操作")),
            copy.copy(profile=Profile(avoids=setOf("未知"))), copy.put(meal.copy(rating="无效")),
            copy.copy(history=listOf(history.copy(day="bad"))),copy.put(meal.copy(comment="x".repeat(121))),
            copy.copy(history=listOf(history.copy(chosen="03"))))
        val bad = invalid.map { codec.encodeToString(it) } + listOf("{}", """{"version":1,"profile":{}}""")
        bad.forEach { raw ->
            val error = runCatching { checkedSnapshot(raw) }.exceptionOrNull()
            assertEquals("bad_snapshot", (error as SyncError).code)
        }
        assertTrue(restorePreview(copy,null).contains("云端记录已删除"))
        assertTrue(restorePreview(copy,Personal()).contains("1 → 0"))
    }

    @Test fun logoutDistinguishesConfirmationExpiredOfflineAndLostResponse() = runBlocking {
        assertEquals(LogoutResult.REVOKED,endRemoteSession { })
        assertEquals(LogoutResult.EXPIRED,endRemoteSession { throw SyncError("session_expired") })
        assertEquals(LogoutResult.UNREACHABLE,endRemoteSession { throw NoRouteToHostException() })
        assertEquals(LogoutResult.UNKNOWN,endRemoteSession { throw SocketTimeoutException() })
        assertEquals(LogoutResult.UNKNOWN,endRemoteSession { throw SyncError("rate_limited") })
    }

    @Test fun lateExpiryCannotLogOutANewSessionAndExpiryDoesNotClearLocalData() {
        val bridge = object: SyncBridge {
            override var currentUser: String? = null
            override var isMaintainer = false
            override fun switchAccount(user:String?,maintainer:Boolean) {
                currentUser = user
                isMaintainer = maintainer
            }
            override fun exportPrivate() = error("no automatic upload")
            override fun importPrivate(json:String) = error("no automatic restore")
            override fun clearPrivate() = error("no automatic deletion")
        }
        try {
            val expired = auth(expires=0L)
            SyncClient.open(bridge,expired)
            assertTrue(SyncClient.expireIfNeeded(bridge))
            assertNull(bridge.currentUser)
            assertEquals("student",SyncClient.expiredUser)
            val next = auth()
            SyncClient.open(bridge,next)
            assertFalse(SyncClient.expire(bridge,expired))
            assertSame(next,SyncClient.session)
            assertEquals("student",bridge.currentUser)
            assertNull(SyncClient.expiredUser)
        } finally {
            SyncClient.leave(bridge)
        }
    }
}
