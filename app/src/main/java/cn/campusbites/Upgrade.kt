package cn.campusbites

import android.content.Context
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.LinkOption.NOFOLLOW_LINKS

/** Only the application's own 0.1–0.4 storage locations. No snapshot, key or value is opened. */
object Upgrade {
    private val preferences = listOf("capsule-v2", "sync_versions")
    private val cacheFolders = setOf("image_cache", "image-cache", "images", "coil_image_cache", "http-cache")
    private val publicFile = Regex("""public-menu-(?:v1-[a-zA-Z0-9-]+\.json|[a-zA-Z0-9-]+\.tmp)""")

    private fun children(dir: File): List<File> {
        if (Files.notExists(dir.toPath(),NOFOLLOW_LINKS)) return emptyList()
        if (!Files.isDirectory(dir.toPath(),NOFOLLOW_LINKS)) throw IOException()
        return dir.listFiles()?.toList() ?: throw IOException()
    }

    private fun targets(context: Context): List<File> = buildList {
        val root = context.applicationContext.dataDir
        addAll(children(File(root,"shared_prefs")).filter { f ->
            preferences.any { f.name == "$it.xml" || f.name == "$it.xml.bak" || f.name == "$it.xml.tmp" }
        })
        for (folder in listOf("files","cache")) {
            for (f in children(File(root,folder))) {
                if (publicFile.matches(f.name) || f.name in cacheFolders) add(f)
            }
        }
    }

    // An unreadable location must keep the upgrade gate closed. The UI can retry after interruption.
    fun count(context: Context): Int = try {
        targets(context).size
    } catch (_: IOException) {
        1
    } catch (_: SecurityException) {
        1
    }

    private fun erase(file: File) {
        if (Files.isDirectory(file.toPath(),NOFOLLOW_LINKS)) children(file).forEach(::erase)
        Files.deleteIfExists(file.toPath())
    }

    /** Invoked only on explicit confirmation. Retrying is safe if part of the list was removed. */
    fun clear(context: Context): Boolean = try {
        val pending = targets(context)
        for (name in preferences) {
            if (pending.any { it.name == "$name.xml" || it.name == "$name.xml.bak" }) {
                context.applicationContext.deleteSharedPreferences(name)
            }
        }
        pending.forEach(::erase)
        targets(context).isEmpty()
    } catch (_: IOException) {
        false
    } catch (_: SecurityException) {
        false
    }
}
