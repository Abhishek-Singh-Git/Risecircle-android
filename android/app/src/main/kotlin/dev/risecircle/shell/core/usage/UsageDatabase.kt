package dev.risecircle.shell.core.usage

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Index
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

@Entity(
    tableName = "usage_summaries",
    primaryKeys = ["generation", "date"],
    indices = [Index(value = ["generation", "expiresAtMs"])]
)
data class SealedUsageSummary(
    val generation: String,
    val date: String,
    val updatedAtMs: Long,
    val expiresAtMs: Long,
    val sealedPayload: ByteArray
)

@Dao
interface UsageSummaryDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(row: SealedUsageSummary)

    @Query("SELECT * FROM usage_summaries WHERE generation = :generation AND date = :date LIMIT 1")
    suspend fun find(generation: String, date: String): SealedUsageSummary?

    @Query("DELETE FROM usage_summaries WHERE expiresAtMs <= :nowMs")
    suspend fun purgeExpired(nowMs: Long): Int

    @Query("DELETE FROM usage_summaries WHERE generation = :generation")
    suspend fun purgeGeneration(generation: String): Int

    @Query("DELETE FROM usage_summaries")
    suspend fun purgeAll(): Int
}

@Database(entities = [SealedUsageSummary::class], version = 1, exportSchema = true)
abstract class UsageDatabase : RoomDatabase() {
    abstract fun summaries(): UsageSummaryDao

    companion object {
        fun open(context: Context): UsageDatabase {
            val app = context.applicationContext
            val name = "usage_private.db"
            app.getDatabasePath(name).parentFile?.let { dir ->
                check(dir.isDirectory || dir.mkdirs() || dir.isDirectory) {
                    "Unable to create database directory: ${dir.absolutePath}"
                }
            }
            return Room.databaseBuilder(app, UsageDatabase::class.java, name)
                .build()
        }
    }
}

@Singleton
class UsageVault @Inject constructor() {
    private val store get() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    private fun alias(gen: String) = "rise.usage.$gen"

    fun seal(gen: String, date: String, plain: ByteArray): ByteArray {
        val existing = store.getKey(alias(gen), null) as? SecretKey
        val key = existing ?: KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(
                KeyGenParameterSpec.Builder(
                    alias(gen),
                    KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
                )
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    .setRandomizedEncryptionRequired(true)
                    .build()
            )
            generateKey()
        }
        return Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.ENCRYPT_MODE, key)
            updateAAD("$gen:$date".encodeToByteArray())
            iv + doFinal(plain)
        }
    }

    fun open(gen: String, date: String, sealed: ByteArray): ByteArray? {
        if (sealed.size < 28) return null
        val key = store.getKey(alias(gen), null) as? SecretKey ?: return null
        return runCatching {
            Cipher.getInstance("AES/GCM/NoPadding").run {
                init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, sealed, 0, 12))
                updateAAD("$gen:$date".encodeToByteArray())
                doFinal(sealed, 12, sealed.size - 12)
            }
        }.getOrNull()
    }

    fun destroy(gen: String) {
        runCatching { store.deleteEntry(alias(gen)) }
    }
}

@Singleton
class PrivateUsageStore @Inject constructor(
    @ApplicationContext private val context: Context,
    private val vault: UsageVault,
    private val dispatchers: AppDispatchers
) {
    private val db by lazy { UsageDatabase.open(context) }
    private val json = Json { ignoreUnknownKeys = true }

    companion object {
        /** D21: Raw device events/summaries stay on device for <= 48 hours. */
        const val RETENTION_MS: Long = 48L * 60L * 60L * 1000L
    }

    suspend fun save(snapshot: UsageSnapshot, nowMs: Long) = withContext(dispatchers.io) {
        db.summaries().purgeExpired(nowMs)
        val plain = json.encodeToString(snapshot).encodeToByteArray()
        val sealed = vault.seal(snapshot.sourceGeneration, snapshot.date, plain)
        db.summaries().upsert(
            SealedUsageSummary(
                generation = snapshot.sourceGeneration,
                date = snapshot.date,
                updatedAtMs = nowMs,
                expiresAtMs = nowMs + RETENTION_MS,
                sealedPayload = sealed
            )
        )
    }

    suspend fun load(generation: String, date: String, nowMs: Long): UsageSnapshot? = withContext(dispatchers.io) {
        db.summaries().purgeExpired(nowMs)
        val row = db.summaries().find(generation, date) ?: return@withContext null
        val plain = vault.open(generation, date, row.sealedPayload) ?: return@withContext null
        val decoded = runCatching { json.decodeFromString<UsageSnapshot>(plain.decodeToString()) }.getOrNull()
            ?: return@withContext null
        val stale = (nowMs - decoded.asOfMs) > UsageSnapshot.STALE_THRESHOLD_MS
        decoded.copy(isStale = stale)
    }

    suspend fun purgeAllOnRevocation(generation: String?) = withContext(dispatchers.io) {
        db.summaries().purgeAll()
        if (!generation.isNullOrBlank()) {
            vault.destroy(generation)
        }
    }
}
