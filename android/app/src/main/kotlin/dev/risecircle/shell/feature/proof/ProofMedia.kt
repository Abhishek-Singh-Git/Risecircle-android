package dev.risecircle.shell.feature.proof

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaDataSource
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import java.io.IOException
import java.io.InputStream
import okio.buffer
import okio.source

internal const val IMAGE_LIMIT = 8 * 1024 * 1024
internal const val VIDEO_LIMIT = 25 * 1024 * 1024

internal fun readBounded(stream: InputStream, limit: Int): ByteArray? =
    stream.source().buffer().use { source ->
        if (source.request(limit + 1L)) null else source.readByteArray().takeIf { it.isNotEmpty() }
    }

internal class MemoryMedia(private val bytes: ByteArray) : MediaDataSource() {
    override fun getSize() = bytes.size.toLong()
    override fun close() = Unit
    override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int {
        if (size == 0) return 0
        if (position < 0 || position >= bytes.size) return -1
        val start = position.toInt()
        val n = minOf(size, bytes.size - start)
        bytes.copyInto(buffer, offset, start, start + n)
        return n
    }
}

internal fun isMp4(bytes: ByteArray): Boolean =
    bytes.size >= 12 && String(bytes, 4, 4, Charsets.US_ASCII) == "ftyp"

private fun validVideo(bytes: ByteArray): Boolean {
    if (!isMp4(bytes)) return false
    val extractor = MediaExtractor()
    return try {
        extractor.setDataSource(MemoryMedia(bytes))
        val tracks = (0 until extractor.trackCount).map { extractor.getTrackFormat(it) }
        val video = tracks.singleOrNull { it.getString(MediaFormat.KEY_MIME)?.startsWith("video/") == true }
        video?.getString(MediaFormat.KEY_MIME) == "video/avc" &&
            tracks.all { it.containsKey(MediaFormat.KEY_DURATION) &&
                it.getLong(MediaFormat.KEY_DURATION) in 1L..10_000_000L }
    } finally {
        extractor.release()
    }
}

private fun imageBounds(bytes: ByteArray): BitmapFactory.Options? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
    return bounds.takeIf { it.outWidth > 0 && it.outHeight > 0 &&
        it.outWidth.toLong() * it.outHeight <= 20_000_000L }
}

internal fun decodeFrame(bytes: ByteArray): Bitmap? {
    val bounds = imageBounds(bytes) ?: return null
    bounds.inJustDecodeBounds = false
    bounds.inSampleSize = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / bounds.inSampleSize > 2048)
        bounds.inSampleSize *= 2
    return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
}

internal fun readSelection(resolver: ContentResolver, uri: Uri, video: Boolean): Pair<String, ByteArray>? {
    if (uri.scheme != ContentResolver.SCHEME_CONTENT) return null
    return try {
        val mime = resolver.getType(uri) ?: return null
        if (if (video) mime != "video/mp4" else mime !in setOf("image/jpeg", "image/png")) return null
        val bytes = readBounded(resolver.openInputStream(uri) ?: return null,
            if (video) VIDEO_LIMIT else IMAGE_LIMIT) ?: return null
        if (if (video) validVideo(bytes) else imageBounds(bytes)?.outMimeType == mime) mime to bytes
        else { bytes.fill(0); null }
    } catch (_: IOException) {
        null
    } catch (_: RuntimeException) {
        null
    }
}
