package dev.risecircle.shell.core.session

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import dagger.hilt.android.qualifiers.ApplicationContext
import dev.risecircle.shell.core.concurrency.AppDispatchers
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.withContext

/** Keystore-backed storage for refresh material only. Excluded from Room, backups, and SavedStateHandle. */
interface RefreshVault {
    suspend fun saveRefreshToken(token: String)
    suspend fun readRefreshToken(): String?
    suspend fun clearRefreshToken()
    suspend fun setPendingRemoteLogout(pending: Boolean)
    suspend fun isPendingRemoteLogout(): Boolean
}

@Singleton
class KeystoreRefreshVault @Inject constructor(
    @ApplicationContext private val context: Context,
    private val threads: AppDispatchers
) : RefreshVault {
    private val alias = "rise.session.refresh.v1"
    private val aad = "rise.session.refresh.v1".encodeToByteArray()

    private fun ensureDir(dir: File): File {
        check(dir.isDirectory || dir.mkdirs() || dir.isDirectory) {
            "Unable to create no-backup directory: ${dir.absolutePath}"
        }
        return dir
    }

    private fun tokenFile(): File = File(context.noBackupFilesDir, "session_refresh.bin")
    private fun pendingFile(): File = File(context.noBackupFilesDir, "session_logout_pending.flag")

    private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun existingKey(): SecretKey? = keyStore().getKey(alias, null) as? SecretKey

    private fun getOrCreateKey(): SecretKey = existingKey() ?: KeyGenerator.getInstance(
        KeyProperties.KEY_ALGORITHM_AES,
        "AndroidKeyStore"
    ).run {
        init(
            KeyGenParameterSpec.Builder(
                alias,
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

    override suspend fun saveRefreshToken(token: String) = withContext(threads.io) {
        val sealed = Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            updateAAD(aad)
            check(iv.size == 12)
            iv + doFinal(token.encodeToByteArray())
        }
        val file = tokenFile()
        val parent = ensureDir(checkNotNull(file.parentFile) { "Missing parent directory for ${file.absolutePath}" })
        val tmp = File(parent, "${file.name}.tmp")
        tmp.writeBytes(sealed)
        if (!tmp.renameTo(file)) {
            file.writeBytes(sealed)
            tmp.delete()
        }
        Unit
    }

    override suspend fun readRefreshToken(): String? = withContext(threads.io) {
        val file = tokenFile()
        if (!file.exists()) return@withContext null
        val bytes = file.readBytes()
        if (bytes.size < 28) {
            clearRefreshToken()
            return@withContext null
        }
        val key = existingKey() ?: run {
            clearRefreshToken()
            return@withContext null
        }
        return@withContext try {
            val plain = Cipher.getInstance("AES/GCM/NoPadding").run {
                init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, bytes, 0, 12))
                updateAAD(aad)
                doFinal(bytes, 12, bytes.size - 12)
            }
            plain.decodeToString()
        } catch (_: Exception) {
            clearRefreshToken()
            null
        }
    }

    override suspend fun clearRefreshToken() = withContext(threads.io) {
        tokenFile().delete()
        runCatching { keyStore().deleteEntry(alias) }
        Unit
    }

    override suspend fun setPendingRemoteLogout(pending: Boolean) = withContext(threads.io) {
        val file = pendingFile()
        if (pending) {
            ensureDir(checkNotNull(file.parentFile) { "Missing parent directory for ${file.absolutePath}" })
            file.writeText("1")
        } else {
            file.delete()
        }
        Unit
    }

    override suspend fun isPendingRemoteLogout(): Boolean = withContext(threads.io) {
        pendingFile().exists()
    }
}
