package dev.risecircle.shell.core.storage

import java.util.Base64

// Only call inside serialized DataStore edits on IO. Never overwrite unreadable records.
internal object PrivateRecords {
    private const val prefix = "sealed.1:"
    private val vault = Vault()

    fun seal(domain: String, text: String): String = prefix +
        Base64.getEncoder().encodeToString(vault.seal(domain, domain, text.encodeToByteArray()))

    fun read(domain: String, value: String): String {
        require(value.startsWith(prefix))
        val bytes = Base64.getDecoder().decode(value.removePrefix(prefix))
        return vault.open(Operation(domain, domain, "pending", bytes)).decodeToString()
    }
}
