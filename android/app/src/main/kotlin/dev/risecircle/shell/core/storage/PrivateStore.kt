package dev.risecircle.shell.core.storage

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.preferencesDataStore
import androidx.room.*
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import java.security.KeyStore
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext

/** A fresh random local namespace issued on each account switch, never a user identifier. */
data class Generation(val id: UUID)

enum class Phase { pending, sending, unknown, confirmed, failed }

@Entity(tableName = "operations", indices = [Index(value = ["generation", "state"])])
data class Operation(
    @PrimaryKey val id: String,
    val generation: String,
    val state: String,
    val sealedMetadata: ByteArray
)

@Dao
interface Operations {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(row: Operation): Long

    @Query("SELECT * FROM operations WHERE generation=:gen AND id=:id")
    suspend fun find(gen: String, id: String): Operation?

    @Query("SELECT id FROM operations WHERE generation=:gen AND state='pending'")
    suspend fun pending(gen: String): List<String>

    @Query("UPDATE operations SET state=:next WHERE generation=:gen AND id=:id AND state=:prior")
    suspend fun transition(gen: String, id: String, prior: String, next: String): Int

    @Query("UPDATE operations SET state='unknown' WHERE generation=:gen AND state='sending'")
    suspend fun interrupted(gen: String)

    @Query("SELECT DISTINCT generation FROM operations WHERE generation != :gen")
    suspend fun obsolete(gen: String): List<String>

    @Query("DELETE FROM operations WHERE generation != :gen")
    suspend fun removeOthers(gen: String)

    @Query("DELETE FROM operations WHERE generation=:gen")
    suspend fun clear(gen: String)
}

@Database(entities = [Operation::class], version = 2, exportSchema = true)
abstract class PrivateStore : RoomDatabase() {
    abstract fun operations(): Operations

    companion object {
        // Version 1 is the unindexed S08 baseline. No pre-S08 app database existed.
        val indexMigration = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("CREATE INDEX index_operations_generation_state ON operations(generation,state)")
            }
        }

        fun open(context: Context, name: String): PrivateStore {
            val app = context.applicationContext
            app.getDatabasePath(name).parentFile?.let { dir ->
                check(dir.isDirectory || dir.mkdirs() || dir.isDirectory) {
                    "Unable to create database directory: ${dir.absolutePath}"
                }
            }
            return Room.databaseBuilder(app, PrivateStore::class.java, name)
                .addMigrations(indexMigration).build()
        }
    }
}

/** Called only by the IO-confined queue. Neither keys nor clear intent data leave this layer. */
internal class Vault @Inject constructor() {
    private val store get() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    private fun alias(gen: String) = "rise.queue.$gen"
    private fun existing(gen: String) = store.getKey(alias(gen), null) as? SecretKey

    fun destroy(gen: String) = store.deleteEntry(alias(gen))

    fun seal(gen: String, id: String, data: ByteArray): ByteArray {
        val key = existing(gen) ?: KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias(gen),
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256).setRandomizedEncryptionRequired(true).build())
            generateKey()
        }
        return Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.ENCRYPT_MODE, key)
            updateAAD("$gen:$id".encodeToByteArray())
            check(iv.size == 12)
            iv + doFinal(data)
        }
    }

    fun open(row: Operation): ByteArray {
        val bytes = row.sealedMetadata
        require(bytes.size >= 28)
        val key = existing(row.generation) ?: throw java.security.InvalidKeyException()
        return Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, bytes, 0, 12))
            updateAAD("${row.generation}:${row.id}".encodeToByteArray())
            doFinal(bytes, 12, bytes.size - 12)
        }
    }
}

private val Context.preferences by preferencesDataStore("display")

@Singleton
class DisplayPreferences @Inject constructor(
    @ApplicationContext private val context: Context, private val threads: AppDispatchers
) {
    private val reduced = booleanPreferencesKey("reduce_motion")
    val reduceMotion get() = context.preferences.data.map { it[reduced] ?: false }
    suspend fun setReduceMotion(value: Boolean) = withContext(threads.io) {
        context.preferences.edit { it[reduced] = value }
        Unit
    }
}
