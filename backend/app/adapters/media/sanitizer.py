"""Media inspection and re-encoding sanitizer (Pillow + FFmpeg/ffprobe, no shell interpolation)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MiB
MAX_IMAGE_PIXELS = 20_000_000  # 20 MP
MAX_VIDEO_BYTES = 25 * 1024 * 1024  # 25 MiB
MAX_VIDEO_DURATION_MS = 10_000  # 10.000 s
FFMPEG_TIMEOUT_SECONDS = 20

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class MediaValidationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class SanitizedMedia:
    data: bytes
    mime_type: str
    width: int
    height: int
    duration_ms: int | None
    sha256_hex: str
    byte_length: int


def sanitize_image(raw: bytes, *, expected_mime: str) -> SanitizedMedia:
    if len(raw) > MAX_IMAGE_BYTES:
        raise MediaValidationError("exceeds_size")
    expected_fmt = "JPEG" if expected_mime == "image/jpeg" else "PNG"
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(raw)) as img:
            if img.format != expected_fmt:
                raise MediaValidationError("corrupt_container")
            width, height = img.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise MediaValidationError("exceeds_dimensions")
            rgb_mode = "RGB" if expected_fmt == "JPEG" else ("RGBA" if "A" in img.mode else "RGB")
            converted = img.convert(rgb_mode)
            clean = Image.new(rgb_mode, (width, height))
            clean.putdata(list(converted.get_flattened_data()))
            out = io.BytesIO()
            if expected_fmt == "JPEG":
                clean.save(out, format="JPEG", quality=90, optimize=True)
            else:
                clean.save(out, format="PNG", optimize=True)
            sanitized_bytes = out.getvalue()
    except MediaValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise MediaValidationError("decompression_bomb") from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise MediaValidationError("corrupt_container") from exc

    if len(sanitized_bytes) > MAX_IMAGE_BYTES:
        raise MediaValidationError("exceeds_size")

    # Re-validate output bytes and ensure zero EXIF/metadata survived
    try:
        with Image.open(io.BytesIO(sanitized_bytes)) as recheck:
            if recheck.format != expected_fmt or recheck.size != (width, height):
                raise MediaValidationError("corrupt_container")
            if recheck.info.get("exif"):
                raise MediaValidationError("metadata_present")
    except MediaValidationError:
        raise
    except Exception as exc:
        raise MediaValidationError("corrupt_container") from exc

    return SanitizedMedia(
        data=sanitized_bytes,
        mime_type=expected_mime,
        width=width,
        height=height,
        duration_ms=None,
        sha256_hex=hashlib.sha256(sanitized_bytes).hexdigest(),
        byte_length=len(sanitized_bytes),
    )


def _ffprobe(path: Path) -> dict[str, Any]:
    exe = shutil.which("ffprobe") or "ffprobe"
    proc = subprocess.run(  # noqa: S603
        [
            exe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            "-protocol_whitelist",
            "file,pipe",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=FFMPEG_TIMEOUT_SECONDS,
        shell=False,
        check=False,
    )
    if proc.returncode != 0:
        raise MediaValidationError("corrupt_container")
    try:
        data: dict[str, Any] = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise MediaValidationError("corrupt_container") from exc
    return data


def _extract_video_info(probe: dict[str, Any]) -> tuple[int, int, int]:
    fmt_name = str(probe.get("format", {}).get("format_name", ""))
    if "mp4" not in fmt_name and "mov" not in fmt_name:
        raise MediaValidationError("corrupt_container")

    streams = probe.get("streams", [])
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    other_streams = [s for s in streams if s.get("codec_type") not in {"video", "audio"}]
    if len(video_streams) != 1 or len(audio_streams) > 1 or other_streams:
        raise MediaValidationError("extra_streams")

    v = video_streams[0]
    if str(v.get("codec_name", "")).lower() != "h264":
        raise MediaValidationError("unsupported_codec")
    if audio_streams and str(audio_streams[0].get("codec_name", "")).lower() != "aac":
        raise MediaValidationError("unsupported_codec")

    width = int(v.get("width", 0))
    height = int(v.get("height", 0))
    if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
        raise MediaValidationError("exceeds_dimensions")

    dur_candidates: list[float] = []
    for raw_dur in (v.get("duration"), probe.get("format", {}).get("duration")):
        if raw_dur is not None:
            try:
                dur_candidates.append(float(raw_dur))
            except (TypeError, ValueError):
                pass
    if not dur_candidates:
        raise MediaValidationError("corrupt_container")
    duration_ms = round(max(dur_candidates) * 1000.0)
    if duration_ms <= 0:
        raise MediaValidationError("corrupt_container")
    if duration_ms > MAX_VIDEO_DURATION_MS:
        raise MediaValidationError("exceeds_duration")
    return width, height, duration_ms


def sanitize_video(raw: bytes) -> SanitizedMedia:
    if len(raw) > MAX_VIDEO_BYTES:
        raise MediaValidationError("exceeds_size")

    with tempfile.TemporaryDirectory(prefix="rise_media_") as tmpdir:
        in_path = Path(tmpdir) / "input.mp4"
        out_path = Path(tmpdir) / "clean.mp4"
        in_path.write_bytes(raw)

        in_probe = _ffprobe(in_path)
        _extract_video_info(in_probe)

        ffmpeg_exe = shutil.which("ffmpeg") or "ffmpeg"
        cmd = [
            ffmpeg_exe,
            "-y",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(in_path),
            "-map",
            "0:v:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-an",
            str(out_path),
        ]
        proc = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            timeout=FFMPEG_TIMEOUT_SECONDS,
            shell=False,
            check=False,
        )
        if proc.returncode != 0 or not out_path.exists():
            raise MediaValidationError("corrupt_container")

        sanitized_bytes = out_path.read_bytes()
        if len(sanitized_bytes) > MAX_VIDEO_BYTES:
            raise MediaValidationError("exceeds_size")

        out_probe = _ffprobe(out_path)
        width, height, duration_ms = _extract_video_info(out_probe)
        tags = out_probe.get("format", {}).get("tags", {})
        if any(k.lower() in {"location", "com.apple.quicktime.location.iso6709"} for k in tags):
            raise MediaValidationError("metadata_present")

    return SanitizedMedia(
        data=sanitized_bytes,
        mime_type="video/mp4",
        width=width,
        height=height,
        duration_ms=duration_ms,
        sha256_hex=hashlib.sha256(sanitized_bytes).hexdigest(),
        byte_length=len(sanitized_bytes),
    )


def sanitize_media(raw: bytes, *, expected_mime: str) -> SanitizedMedia:
    if expected_mime in {"image/jpeg", "image/png"}:
        return sanitize_image(raw, expected_mime=expected_mime)
    if expected_mime == "video/mp4":
        return sanitize_video(raw)
    raise MediaValidationError("unsupported_codec")
