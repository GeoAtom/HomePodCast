"""Scope HomePod-only playback to sessions on the selected Windows output."""

import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time

import comtypes
from pycaw.api.audioclient import IChannelAudioVolume
from pycaw.callbacks import AudioSessionNotification
from pycaw.pycaw import (
    AudioUtilities, IAudioEndpointVolume, IAudioSessionControl2, IAudioSessionManager2,
)

# Windows applies per-channel factors before the float loopback tap. -140 dB
# makes local playback effectively silent, without changing the endpoint mute
# flag or moving the Windows/app volume sliders. Only decode validated blocks.
QUIET_GAIN = 1e-7
BACKUP = Path(os.environ.get("APPDATA", ".")) / "HomePodCast" / "restore-channels.json"


def endpoint_interface(source_id, interface):
    device = AudioUtilities.GetDeviceEnumerator().GetDevice(source_id)
    if device.GetId() != source_id:
        raise ValueError("The audio output has changed")
    return device.Activate(interface._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(interface)


def sessions(manager):
    items = manager.GetSessionEnumerator()
    for i in range(items.GetCount()):
        ctl = items.GetSession(i)
        if ctl:
            yield ctl.QueryInterface(IAudioSessionControl2)


def render_sessions(source_id):
    """Active app sessions on the selected speaker, excluding system sounds."""
    manager = endpoint_interface(source_id, IAudioSessionManager2)
    for session in sessions(manager):
        if session.GetState() == 1 and session.GetProcessId() not in (0, os.getpid()):
            yield session


def _session_key(session):
    # Windows session IDs may contain executable paths. Keep only a hash.
    return hashlib.sha256(session.GetSessionIdentifier().encode("utf-8")).hexdigest()


def _ours(current, original):
    return math.isclose(current, original * QUIET_GAIN, rel_tol=1e-5)


def _gain_layers(value, original):
    """Count applications of our float32 gain, including older nested writes."""
    if value <= 0 or original <= 0:
        return 0
    for depth in range(1, 7):
        original = ctypes.c_float(original * QUIET_GAIN).value
        if original == 0 or value > original * 1.000001:
            break
        if math.isclose(value, original, rel_tol=1e-6):
            return depth
    return 0


def _baseline(value, previous):
    # Windows can copy an app's saved channels to a *different* session ID.
    # A new session must not multiply an inherited quiet value by the gain again.
    if _gain_layers(value, previous):
        return 1.0 if _gain_layers(previous, 1.0) else previous
    if _gain_layers(value, 1.0):
        return 1.0
    return value


def _restore(control, before):
    """Only undo values we wrote. Preserve any intervening manual changes."""
    failed = False
    for i, original in enumerate(before):
        try:
            current = control.GetChannelVolume(i)
            if 0 < original <= 1 and _gain_layers(current, original):
                control.SetChannelVolume(i, _baseline(current, original), None)
        except Exception:
            failed = True  # still try the other channels
    if failed:
        raise RuntimeError("Could not restore all channels")


def _load():
    try:
        with BACKUP.open(encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return {}


def _save(entries):
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    tmp = BACKUP.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(entries, file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, BACKUP)


def restore_interrupted(sources):
    """Repair owned levels after an unexpected exit, before a new stream."""
    try:
        entries = _load()
        complete = True
        for source_id, *_ in sources:
            saved = entries.get(source_id)
            if not saved:
                continue
            try:
                manager = endpoint_interface(source_id, IAudioSessionManager2)
                for session in sessions(manager):
                    key = _session_key(session)
                    if key in saved:
                        try:
                            _restore(session.QueryInterface(IChannelAudioVolume), saved[key])
                        except Exception:
                            complete = False
                        else:
                            del saved[key]
            except Exception:
                complete = False
            if not saved:
                del entries[source_id]
            _save(entries)
    except Exception:
        # A missing sound device must not prevent the window from opening.
        return False
    return complete


class _NewSession(AudioSessionNotification):
    def on_session_created(self, new_session):
        # Never block a Windows audio callback on COM, I/O or another thread.
        self.changed.set()


class LocalOutput(threading.Thread):
    """Own all channel controls on one COM thread, separate from the sender."""

    def __init__(self, source_id):
        super().__init__(daemon=True)
        self.source_id = source_id
        self._stop_event = threading.Event()
        self.changed = threading.Event()
        self.ready = False
        self.warning = None
        self.volume = 0.0
        self._owned = {}
        self.start()

    def _attach(self, session):
        # Windows exposes the loopback capture client on the render endpoint
        # too. Changing its channels would apply QUIET_GAIN to the mix AGAIN,
        # turning even a full-scale signal into all-zero PCM16 packets.
        if session.GetProcessId() == os.getpid():
            return False
        instance = session.GetSessionInstanceIdentifier()
        if instance in self._owned:
            key, channels, previous = self._owned[instance]
        else:
            channels = session.QueryInterface(IChannelAudioVolume)
            key = _session_key(session)
            previous = self._entries.get(self.source_id, {}).get(key, [])
        levels = [channels.GetChannelVolume(i) for i in range(channels.GetChannelCount())]
        if not levels or not all(0 <= v <= 1 for v in levels):
            raise ValueError("Invalid channel volume")
        pending = []
        for i, value in enumerate(levels):
            original = _baseline(value, previous[i] if i < len(previous) else 0.0)
            levels[i] = original
            # Unknown values below our floor are already quiet. Leave them
            # alone. Repair an exact nested write back to a single layer.
            if original > QUIET_GAIN and not _ours(value, original):
                pending.append(i)
        saved = self._entries.setdefault(self.source_id, {})
        if saved.get(key) != levels:
            saved[key] = levels
            _save(self._entries)  # back up before the first write
        self._owned[instance] = (key, channels, levels)
        for i in pending:
            value = levels[i]
            channels.SetChannelVolume(i, value * QUIET_GAIN, None)
            if not _ours(channels.GetChannelVolume(i), value):
                # A driver may quantize our value to zero. Undo it immediately.
                channels.SetChannelVolume(i, value, None)
                raise RuntimeError("Channel volume unavailable")
        return True

    def _restore_all(self):
        if not self._owned:
            return
        failed = set()
        saved = self._entries[self.source_id]
        for key, control, before in self._owned.values():
            try:
                _restore(control, before)
            except Exception:
                failed.add(key)
        for key, _, _ in self._owned.values():
            if key not in failed:
                saved.pop(key, None)
        self._owned.clear()
        if not saved:
            del self._entries[self.source_id]
        if failed:
            self.warning = "restore_failed"
        _save(self._entries)

    def _watch(self):
        self._entries = _load()
        manager = endpoint_interface(self.source_id, IAudioSessionManager2)
        volume = endpoint_interface(self.source_id, IAudioEndpointVolume)
        notify = _NewSession()
        notify.changed = self.changed
        manager.RegisterSessionNotification(notify)
        try:
            refresh = 0
            while not self._stop_event.is_set():
                if self.changed.is_set() or time.monotonic() >= refresh:
                    self.changed.clear()
                    available = False
                    for session in sessions(manager):
                        if self._stop_event.is_set():
                            return
                        if session.GetState() != 2 and self._attach(session):
                            available = True
                    refresh = time.monotonic() + 2
                # Read-only. Keyboard volume and manual mute stay with Windows.
                self.volume = 0.0 if volume.GetMute() else volume.GetMasterVolumeLevelScalar()
                self.ready = available and not self._stop_event.is_set()
                self.changed.wait(0.08)
        finally:
            manager.UnregisterSessionNotification(notify)

    def run(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        try:
            try:
                self._watch()
            except Exception:
                self.warning = "mute_failed"
            finally:
                self.ready = False
                self._restore_all()
        except Exception:
            self.warning = "restore_failed"
        finally:
            ctypes.windll.ole32.CoUninitialize()

    def close(self):
        self.ready = False
        self._stop_event.set()
        self.changed.set()
        self.join(2)
        if self.is_alive() or self.warning == "restore_failed":
            raise RuntimeError("Channel restoration incomplete")
