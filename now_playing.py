"""Read Windows media information off the audio thread. No external lookups."""

import asyncio
from dataclasses import dataclass
import io
from pathlib import Path
import threading

from PIL import Image
import psutil
from pycaw.pycaw import AudioUtilities

from windows_audio import render_sessions

MAX_BYTES = 6 * 1024 * 1024


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    album: str
    artwork: bytes | None


def jpeg(data):
    with Image.open(io.BytesIO(data)) as picture:
        if picture.width * picture.height > 16_000_000:
            return None
        picture.thumbnail((512, 512))
        result = io.BytesIO()
        picture.convert("RGB").save(result, "JPEG", quality=85)
        return result.getvalue()


async def read_cover(reference):
    from winrt.windows.storage.streams import DataReader

    stream = await reference.open_read_async()
    try:
        size = stream.size
        if not 0 < size <= MAX_BYTES:
            return None
        reader = DataReader(stream)
        try:
            if await reader.load_async(size) != size:
                return None
            data = bytearray(size)
            reader.read_bytes(data)
            return jpeg(data)
        finally:
            reader.close()
    finally:
        stream.close()


def matches_output(source_id, app_id):
    """Avoid sending a different device's now-playing information."""
    sessions = list(render_sessions(source_id))
    if not sessions:
        return False
    # Some players use an opaque app ID unrelated to their executable.
    if AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(0, 1).GetCount() == 1:
        return True
    for session in sessions:
        try:
            name = Path(psutil.Process(session.GetProcessId()).name()).stem.casefold()
        except psutil.Error:
            continue
        if name and name in app_id.casefold():
            return True
    return False


class NowPlaying(threading.Thread):
    """Publish immutable snapshots. Each output sends only changed snapshots."""

    def __init__(self, source_id):
        super().__init__(daemon=True)
        self.source_id = source_id
        self.track = None
        self._stop_event = threading.Event()
        self._last_key = None
        self._manager = None

    def stop(self):
        self._stop_event.set()

    def run(self):
        try:
            from winrt.runtime import init_apartment, uninit_apartment, ApartmentType

            init_apartment(ApartmentType.MULTI_THREADED)
            try:
                asyncio.run(self._watch())
            finally:
                self._manager = None
                uninit_apartment()
        except Exception:
            # Older Windows builds or restricted media access must not stop audio.
            self.track = None

    async def _watch(self):
        while not self._stop_event.is_set():
            try:
                self.track = await asyncio.wait_for(self._read(), 3)
            except Exception:
                self._manager = None
                self.track = None
            if self.track is None:
                self._last_key = None
            self._stop_event.wait(1.5)

    async def _read(self):
        from winrt.windows.media import MediaPlaybackType
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
        )

        if self._manager is None:
            self._manager = await Manager.request_async()
        session = self._manager.get_current_session()
        if not session:
            return None
        info = session.get_playback_info()
        if not info or info.playback_status != Status.PLAYING:
            return None
        app_id = session.source_app_user_model_id
        if not matches_output(self.source_id, app_id):
            return None
        item = await session.try_get_media_properties_async()
        if not item or item.playback_type == MediaPlaybackType.VIDEO:
            return None
        fields = tuple((s or "").strip()[:256] for s in (item.title, item.artist, item.album_title))
        if not any(fields):
            return None
        key = (app_id, *fields)
        if key == self._last_key and self.track and self.track.artwork:
            return self.track
        art = None
        if item.thumbnail:
            try:
                art = await asyncio.wait_for(read_cover(item.thumbnail), 1.5)
            except Exception:
                pass  # cover not available yet, retry on the next poll
        self._last_key = key
        return Track(*fields, art)
