"""Windows application loopback for a floating-point copy before hardware volume.

Only used with a single active render endpoint. Unlike endpoint loopback, the
Windows process API can span multiple devices. Stop on a device change, before
passing on further audio. No driver, microphone, or change of output device.
"""

import ctypes as ct
from ctypes import HRESULT, POINTER as Ptr
from ctypes.wintypes import DWORD
import os
import sys
import threading

from comtypes import COMMETHOD, COMObject, GUID, IUnknown
import numpy as np
from pycaw.callbacks import MMNotificationClient
from pycaw.pycaw import AudioUtilities, IAudioClient, WAVEFORMATEX


class _Operation(IUnknown):
    _iid_ = GUID("{72A22D78-CDE4-431D-B8CC-843A71199B6D}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetActivateResult",
                  (["out"], Ptr(ct.c_long), "status"),
                  (["out"], Ptr(Ptr(IUnknown)), "client")),
    ]


class _Completion(IUnknown):
    _iid_ = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
    _methods_ = [
        COMMETHOD([], HRESULT, "ActivateCompleted", (["in"], Ptr(_Operation), "op")),
    ]


class _AgileObject(IUnknown):
    _iid_ = GUID("{94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90}")
    _methods_ = []


class _Handler(COMObject):
    _com_interfaces_ = [_Completion, _AgileObject]

    def ActivateCompleted(self, op):
        self.ready.set()


class _BlobVariant(ct.Structure):
    _fields_ = [("vt", ct.c_ushort), ("reserved", ct.c_ushort * 3),
                ("size", DWORD), ("data", ct.c_void_p)]


class _CaptureClient(IUnknown):
    _iid_ = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetBuffer",
                  (["out"], Ptr(ct.c_void_p), "samples"),
                  (["out"], Ptr(DWORD), "count"),
                  (["out"], Ptr(DWORD), "flags"),
                  (["in"], ct.c_void_p, "position"), (["in"], ct.c_void_p, "timestamp")),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], DWORD, "count")),
        COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], Ptr(DWORD), "count")),
    ]


def _activate(pid, exclude):
    # AUDIOCLIENT_ACTIVATION_PARAMS in a VT_BLOB (audioclientactivationparams.h).
    params = (DWORD * 3)(1, pid, int(exclude))
    variant = _BlobVariant(65, (ct.c_ushort * 3)(), ct.sizeof(params), ct.addressof(params))
    handler = _Handler()
    handler.ready = threading.Event()
    operation = Ptr(_Operation)()
    activate = ct.OleDLL("Mmdevapi").ActivateAudioInterfaceAsync
    activate.argtypes = [ct.c_wchar_p, Ptr(GUID), Ptr(_BlobVariant), Ptr(_Completion),
                         Ptr(Ptr(_Operation))]
    activate(r"VAD\Process_Loopback", IAudioClient._iid_, variant, handler, ct.byref(operation))
    if not handler.ready.wait(2):
        raise TimeoutError("Windows audio activation timed out")
    status, unknown = operation.GetActivateResult()
    if status < 0:
        raise OSError(status, "Application loopback unavailable")
    return unknown.QueryInterface(IAudioClient)


def _packets(client, rate, active):
    fmt = WAVEFORMATEX(3, 2, rate, rate * 8, 8, 32, 0)  # IEEE float, no PCM dither
    # Keep the capture mix separate from older, attenuated default sessions.
    # The Windows process-loopback client rejects AUDCLNT_STREAMFLAGS_NOPERSIST.
    capture_id = GUID("{B239B25B-AF5D-43B8-B577-E43AB41477D0}")
    flags = 0x00020000 | 0x80000000  # LOOPBACK | AUTOCONVERTPCM
    client.Initialize(0, flags, 200000, 0, fmt, capture_id)
    reader = client.GetService(_CaptureClient._iid_).QueryInterface(_CaptureClient)
    client.Start()
    try:
        while active():
            if not reader.GetNextPacketSize():
                yield None
                continue
            data, count, flags = reader.GetBuffer(None, None)
            try:
                if flags & 2 or not data:  # AUDCLNT_BUFFERFLAGS_SILENT
                    block = np.zeros((count, 2), np.float32)
                else:
                    raw = ct.string_at(data, count * 8)
                    block = np.frombuffer(raw, "<f4").reshape(-1, 2)
            finally:
                reader.ReleaseBuffer(count)
            if active():
                yield block
    finally:
        client.Stop()


class _DeviceChange(MMNotificationClient):
    changed = False

    def on_device_added(self, *_):
        self.changed = True

    on_device_removed = on_device_state_changed = on_device_added


def capture_stereo(source_id, rate, write, stop, enabled):
    """Use the system mix only if it contains exactly the chosen output."""
    if sys.getwindowsversion().build < 20348:
        raise OSError("Application loopback unavailable")
    devices = AudioUtilities.GetDeviceEnumerator()
    change = _DeviceChange()
    devices.RegisterEndpointNotificationCallback(change)
    try:
        outputs = devices.EnumAudioEndpoints(0, 1)  # eRender, DEVICE_STATE_ACTIVE
        if outputs.GetCount() != 1 or outputs.Item(0).GetId() != source_id:
            raise OSError("Cannot isolate this output")
        client = _activate(os.getpid(), exclude=True)

        def active():
            return not change.changed and not stop.is_set() and enabled()

        for block in _packets(client, rate, active):
            if block is None:
                stop.wait(0.002)
            else:
                write(block)
    finally:
        devices.UnregisterEndpointNotificationCallback(change)
