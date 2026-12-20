"""Offline regression tests. No registry writes, network or real audio devices."""

import asyncio
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import numpy as np

import app
import engine
from now_playing import Track, NowPlaying
import process_loopback
import windows_audio


def speaker(identifier, name="Room"):
    return Obj(identifier=identifier, name=name, address="192.0.2.1")


class StartupTests(unittest.TestCase):
    def setUp(self):
        registry = patch.object(app, "winreg")
        self.registry = registry.start()
        self.addCleanup(registry.stop)
        self.entry = None
        self.registry.QueryValueEx.side_effect = self.read
        self.registry.SetValueEx.side_effect = self.write
        self.registry.DeleteValue.side_effect = self.remove

    def read(self, key, name):
        self.assertEqual(name, app.RUN_NAME)
        if self.entry is None:
            raise FileNotFoundError
        return self.entry, self.registry.REG_SZ

    def write(self, key, name, reserved, kind, command):
        self.assertEqual(name, app.RUN_NAME)
        self.entry = command

    def remove(self, key, name):
        self.assertEqual(name, app.RUN_NAME)
        self.entry = None

    def test_first_launch_registers_then_respects_opt_out(self):
        with patch.object(app.sys, "frozen", True, create=True), \
                patch.object(app.sys, "executable", r"C:\Home Pod\HomePodCast.exe"):
            app.initialize_startup(True)
            self.assertEqual(self.entry, r'"C:\Home Pod\HomePodCast.exe" --autostart --minimized')
            app.initialize_startup(False)
            self.assertFalse(app.set_startup(False))
            app.initialize_startup(False)
            self.assertIsNone(self.entry)
            self.registry.SetValueEx.assert_called_once()

    def test_only_update_registered_path_after_move(self):
        with patch.object(app.sys, "frozen", True, create=True):
            app.initialize_startup(False)
            self.registry.SetValueEx.assert_not_called()
            self.entry = "old location"
            app.initialize_startup(False)
            self.assertEqual(self.entry, app.launch_command())

    def test_failed_registration_does_not_show_enabled(self):
        self.registry.CreateKeyEx.side_effect = PermissionError
        app.initialize_startup(True)
        self.assertIsNone(app.startup_command())
        ui = Mock()
        app.App.set_startup(ui, True)
        ui.startup_box.deselect.assert_called_once()


class ResumeTests(unittest.TestCase):
    def scan(self, saved_id, found_id, saved_source="pc"):
        client = app.App.__new__(app.App)
        client.config = {"mode": "mono", "roles": {"mono": saved_id}, "source": saved_source}
        client.last_route = app.saved_route(client.config)
        client.lang, client.mode = "en", "mono"
        client.autostart, client.running = 2, False
        client.confs, client.sources, client.source_index = {}, [("pc", "PC", 2)], 0
        client.scan_button, client.root = Mock(), Mock()
        client.role_boxes = {"mono": Mock()}
        var = Mock()
        var.set.side_effect = lambda label: setattr(var.get, "return_value", label)
        client.role_vars = {"mono": var}
        client.toggle, client.set_status = Mock(), Mock()
        client.scanned([speaker(found_id)], None)
        return client

    def test_start_requires_exact_output_and_speaker_ids(self):
        for saved, found, source in [
            (None, "B", "pc"), ("A", "B", "pc"), ("A", "A", "removed"), (None, None, "pc"),
        ]:
            self.scan(saved, found, source).toggle.assert_not_called()
        client = self.scan("A", "A")
        client.toggle.assert_called_once()

    def test_late_arrival_and_same_name_replacement(self):
        client = self.scan("A", "B")
        self.assertNotEqual(client.role_vars["mono"].get(), "Room")
        client.scanned([speaker("A")], None)
        client.toggle.assert_called_once()
        client.autostart = 0
        client.scanned([speaker("B")], None)
        self.assertNotEqual(client.role_vars["mono"].get(), "Room")

    def test_wrong_channel_order_or_duplicate_cannot_resume(self):
        route = dict(mode="stereo", source="pc", roles=dict(L="a", R="b"))
        self.assertTrue(app.route_matches(route, "stereo", "pc", ["a", "b"]))
        self.assertFalse(app.route_matches(route, "stereo", "pc", ["b", "a"]))
        route["roles"]["R"] = "a"
        self.assertFalse(app.route_matches(route, "stereo", "pc", ["a", "a"]))

    def test_unconfirmed_picks_do_not_replace_last_stream(self):
        last = dict(mode="mono", source="pc", roles={"mono": "A"})
        self.assertEqual(app.saved_route(dict(roles={"mono": "B"}, last_route=last)), last)


class LocalOutputTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        backup = patch.object(windows_audio, "BACKUP", Path(folder.name) / "restore.json")
        backup.start()
        self.addCleanup(backup.stop)
        self.session = Mock()
        self.session.GetState.return_value = 1
        self.session.GetProcessId.return_value = os.getpid() + 1
        self.session.GetSessionInstanceIdentifier.return_value = "instance"
        self.session.GetSessionIdentifier.return_value = "private-path"
        self.levels = [0.8, 0.4]
        self.control = self.session.QueryInterface.return_value
        self.control.GetChannelCount.return_value = 2
        self.control.GetChannelVolume.side_effect = self.levels.__getitem__
        self.control.SetChannelVolume.side_effect = lambda i, v, _: self.levels.__setitem__(i, v)
        with patch.object(windows_audio.LocalOutput, "start"):
            self.guard = windows_audio.LocalOutput("pc")
        self.guard._entries = {}

    def test_no_master_writes_during_volume_changes_or_manual_mute(self):
        manager, master = Mock(), Mock()
        master.GetMute.side_effect = [False, False, True]
        master.GetMasterVolumeLevelScalar.side_effect = [0.4, 0.7]
        readings = []

        def check(timeout):
            readings.append(self.guard.volume)
            np.testing.assert_allclose(self.levels, np.array([.8, .4]) * windows_audio.QUIET_GAIN)
            if len(readings) == 3:
                self.guard._stop_event.set()

        self.guard.changed.wait = check
        with patch.object(windows_audio, "endpoint_interface", side_effect=[manager, master]) as api, \
                patch.object(windows_audio, "sessions", return_value=[self.session]):
            self.guard._watch()
        self.guard._restore_all()
        self.assertEqual(readings, [.4, .7, 0.0])
        self.assertTrue(all(call.args[0] == "pc" for call in api.call_args_list))
        master.SetMute.assert_not_called()
        master.SetMasterVolumeLevelScalar.assert_not_called()
        manager.UnregisterSessionNotification.assert_called_once()
        self.assertEqual(self.levels, [.8, .4])
        self.assertEqual(windows_audio._load(), {})

    def test_loopback_itself_must_never_be_attenuated(self):
        self.session.GetProcessId.return_value = os.getpid()
        self.assertFalse(self.guard._attach(self.session))
        self.session.QueryInterface.assert_not_called()
        self.assertFalse(self.guard._owned)
        self.assertEqual(self.levels, [.8, .4])

    def test_inherited_channel_gain_reaches_sender_exactly_once(self):
        gain = windows_audio.QUIET_GAIN
        for depth in (1, 2, 3):
            # A recreated Windows session can have a new ID AND retain the
            # previous one's volume. Older clients saved the lowered value.
            self.levels[:] = [float(np.float32(gain ** depth))] * 2
            self.guard._attach(self.session)
            self.guard._attach(self.session)
            self.guard.ready, self.guard.volume = True, .52
            capture = engine.Capture("pc", 2)
            capture.local_output = self.guard
            capture._receive(np.full((441, 2), .2, np.float32) * self.levels, self.guard)
            pcm = (capture.ring.read(441) * 32767).astype(">i2")
            self.assertTrue(np.all(pcm == int(.2 * .52 * 32767)))
            self.guard._restore_all()
            self.assertEqual(self.levels, [1, 1])

    def test_restart_with_old_nested_gain_restores_original_values(self):
        gain = windows_audio.QUIET_GAIN
        self.levels[:] = [float(np.float32(gain ** 2)), .4 * gain]
        key = windows_audio._session_key(self.session)
        windows_audio._save({"pc": {key: [float(np.float32(gain)), .4]}})
        with patch.object(windows_audio, "endpoint_interface"), \
                patch.object(windows_audio, "sessions", return_value=[self.session]):
            self.assertTrue(windows_audio.restore_interrupted([("pc", "", 2)]))
        self.assertEqual(self.levels, [1, .4])

    def test_unrecognized_low_and_zero_levels_are_left_alone(self):
        self.levels[:] = [0.0, 2.1e-9]
        self.guard._attach(self.session)
        self.guard._restore_all()
        self.control.SetChannelVolume.assert_not_called()

    def test_refresh_and_manual_edits_are_not_overwritten_on_exit(self):
        self.guard._attach(self.session)
        self.guard._attach(self.session)
        self.assertEqual(self.control.SetChannelVolume.call_count, 2)
        self.levels[0] = .5
        self.guard._attach(self.session)
        self.levels[1] = .9
        self.guard._restore_all()
        self.assertEqual(self.levels, [.5, .9])

    def test_restart_restores_only_owned_levels_on_the_matching_output(self):
        self.guard._attach(self.session)
        self.assertNotIn("private-path", windows_audio.BACKUP.read_text())
        self.levels[1] = .7
        with patch.object(windows_audio, "endpoint_interface") as api, \
                patch.object(windows_audio, "sessions", return_value=[self.session]):
            self.assertTrue(windows_audio.restore_interrupted([("other", "", 2)]))
            api.assert_not_called()
            self.assertTrue(windows_audio.restore_interrupted([("pc", "", 2)]))
        self.assertEqual(self.levels, [.8, .7])
        self.assertEqual(windows_audio._load(), {})

    def test_failed_restore_retains_backup_and_tries_other_channel(self):
        self.guard._attach(self.session)
        self.control.GetChannelVolume.side_effect = [OSError(), self.levels[1]]
        self.guard._restore_all()
        self.assertEqual(self.levels[1], .4)
        self.assertEqual(self.guard.warning, "restore_failed")
        self.assertIn("pc", windows_audio._load())

    def test_driver_rounding_to_zero_rolls_back(self):
        def quantize(i, value, _):
            self.levels[i] = round(value, 4)
        self.control.SetChannelVolume.side_effect = quantize
        with self.assertRaises(RuntimeError):
            self.guard._attach(self.session)
        self.guard._restore_all()
        self.assertEqual(self.levels, [.8, .4])


class CaptureTests(unittest.TestCase):
    def test_zero_volume_does_not_mute_a_group(self):
        for levels in ([0, 36], [55, 42, 0, 25], [0, 0], [None, 50]):
            ui = Mock()
            app.App.sync_volume(ui, [{"volume": v} for v in levels])
            ui.apply_volume.assert_not_called()
            ui.volume.set.assert_called_once_with(min((v for v in levels if v), default=0))
        ui = Mock()
        app.App.sync_volume(ui, [{"volume": 25}, {"volume": 37}])
        ui.volume.set.assert_called_once_with(25)
        ui.apply_volume.assert_called_once()

    def test_float_recovery_rejects_loud_stale_and_invalid_input(self):
        capture = engine.Capture("pc", 2)
        output = Obj(ready=True, changed=threading.Event(), volume=0.5)
        capture.local_output = output
        sample = np.full((441, 2), .4, np.float32)
        capture._receive(sample * windows_audio.QUIET_GAIN, output)
        np.testing.assert_allclose(capture.ring.read(441), sample * .5)
        for value in (1.0, float("nan"), float("inf")):
            capture._receive(sample * value, output)
            self.assertFalse(capture.ring.read(441).any())
        capture._receive(sample * windows_audio.QUIET_GAIN, output)
        self.assertFalse(capture.ring.read(441).any())
        capture.local_output = None
        capture._receive(sample, output)
        self.assertEqual(capture.ring.n, 0)
        capture._receive(sample, None)
        np.testing.assert_array_equal(capture.ring.read(441), sample)

    def test_fallback_refuses_multiple_or_wrong_outputs(self):
        with patch.object(process_loopback, "AudioUtilities") as audio, \
                patch.object(process_loopback, "_activate") as activate, \
                patch.object(process_loopback.sys, "getwindowsversion", return_value=Obj(build=26100)):
            dev = audio.GetDeviceEnumerator.return_value
            outputs = dev.EnumAudioEndpoints.return_value
            outputs.Item.return_value.GetId.return_value = "other"
            for n in (1, 2):
                outputs.GetCount.return_value = n
                with self.assertRaises(OSError):
                    process_loopback.capture_stereo("pc", 44100, Mock(), Mock(), lambda: True)
            activate.assert_not_called()
            self.assertEqual(dev.UnregisterEndpointNotificationCallback.call_count, 2)

    def test_capture_reopens_selected_endpoint_when_switch_is_off(self):
        capture = engine.Capture("pc", 2)
        capture.local_output = Obj(ready=True, changed=threading.Event(), volume=.5)
        device = MagicMock()
        recorder = device.recorder.return_value.__enter__.return_value

        def record(**kwargs):
            capture.stop()
            return np.ones((441, 2), np.float32)

        def alternate(source, rate, write, stop, enabled):
            self.assertTrue(enabled())
            capture.local_output = None
            self.assertFalse(enabled())

        recorder.record.side_effect = record
        with patch.object(engine, "capture_stereo", side_effect=alternate) as loopback:
            capture._record(device)
        loopback.assert_called_once()
        device.recorder.assert_called_once()
        self.assertEqual(capture.ring.n, 441)
        self.assertFalse(capture.blocked)


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_homepod_only_packets_reach_every_output(self):
        for mode in ("mono", "stereo", "quad"):
            e = engine.Engine.__new__(engine.Engine)
            e.capture = engine.Capture("pc", 2)
            guard = Obj(ready=True, changed=threading.Event(), volume=.52)
            e.capture.local_output = guard
            e.now_playing, e.inject = None, {}
            e.buffer_target = e.buffer_ms = 60.0
            e.deadline_ms, e.underruns, e.level = 430.0, 0, 0.0
            elapsed = 0
            e.clock = Obj(ts_now=lambda: elapsed * engine.RATE // 1000)
            e.outputs = [Obj(online=True, begin=Mock(), send=AsyncMock()) for _ in engine.MODES[mode]]
            source = np.tile(np.array([.2, .1], dtype=np.float32), (441, 1))

            async def step(seconds):
                nonlocal elapsed
                elapsed += round(seconds * 1000)
                if elapsed > 800:
                    raise asyncio.CancelledError
                if elapsed % 10 == 0:
                    e.capture._receive(source * windows_audio.QUIET_GAIN, guard)

            with patch.object(engine.asyncio, "sleep", step):
                with self.assertRaises(asyncio.CancelledError):
                    await e._pump(engine.routing_matrix(mode, 2))
            for output in e.outputs:
                self.assertGreater(output.send.await_count, 40)
                for sent in output.send.await_args_list:
                    self.assertGreater(np.frombuffer(sent.args[0], ">i2").min(), 1600)

    async def test_live_toggle_and_stop(self):
        e = engine.Engine.__new__(engine.Engine)
        e._starting = e._task = e._mute = e.pinger = e.now_playing = None
        e._rejoins, e.outputs = {}, []
        e.capture = None
        e.state = "streaming"
        with patch.object(engine, "LocalOutput") as guard:
            await e._set_homepod_only(True)
            guard.assert_not_called()  # not during the test chime
            e.capture = Mock(source_id="pc")
            await e._set_homepod_only(True)
            guard.assert_called_once_with("pc")
            await e._set_homepod_only(False)
            guard.return_value.close.assert_called_once()
            await e._set_homepod_only(True)
            await e._stop()
            self.assertEqual(guard.return_value.close.call_count, 2)
            e.state, e.capture = "stopping", Mock(source_id="pc")
            await e._set_homepod_only(True)
            self.assertEqual(guard.call_count, 2)

    async def test_mute_failure_is_visible(self):
        e = engine.Engine.__new__(engine.Engine)
        e.state = "streaming"
        e.capture, e._mute = Mock(source_id="pc"), None
        with patch.object(engine, "LocalOutput", side_effect=OSError("unavailable")):
            await e._set_homepod_only(True)
        self.assertEqual(e.mute_warning, "mute_failed")

    async def test_exit_during_handshake_cannot_mute_late(self):
        e = engine.Engine.__new__(engine.Engine)
        e.state, e.clock, e.timing = "idle", Mock(), Mock()
        e._starting = e._task = e.capture = e.pinger = e._mute = e.now_playing = None
        e._rejoins, e.outputs = {}, []
        started = asyncio.Event()

        async def wait_for_device(port):
            started.set()
            await asyncio.Event().wait()

        out = Obj(connect=wait_for_device, close=AsyncMock())
        with patch.object(engine, "Output", return_value=out), patch.object(engine, "LocalOutput") as mute:
            task = asyncio.create_task(e._start(["device"], "mono", "pc", 2, None, True, True, True))
            await asyncio.wait_for(started.wait(), 2)
            await e._stop()
            self.assertTrue(task.cancelled())
            self.assertEqual(e.state, "idle")
            mute.assert_not_called()

    async def test_tracks_are_deduplicated_cleared_and_resent_on_rejoin(self):
        def output():
            out = engine.Output(speaker("A"), Mock())
            out.conf.get_service = lambda _: Obj(properties={"md": "0,1,2"})
            out.rtsp = AsyncMock()
            return out

        song = Track("Song", "Artist", "Album", b"JPEG")
        first = output()
        first.update_track(song)
        await first._metadata_task
        first.update_track(song)
        first.rtsp.set_artwork.assert_awaited_once()
        self.assertEqual(first.rtsp.set_metadata.await_args.args[-1].title, "Song")
        first.update_track(Track("Next", "", "", None))
        await first._metadata_task
        self.assertEqual(first.rtsp.exchange.await_args.kwargs["content_type"], "image/none")
        second = output()
        second.update_track(song)
        await second._metadata_task
        second.rtsp.set_artwork.assert_awaited_once()

    async def test_media_stop_and_unmatched_output_clear_cover(self):
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status

        worker = NowPlaying("pc")
        session = Mock(source_app_user_model_id="player")
        session.get_playback_info.return_value = Obj(playback_status=Status.PLAYING)
        item = Obj(title="Song", artist="Artist", album_title="Album", playback_type=None, thumbnail=True)
        session.try_get_media_properties_async = AsyncMock(return_value=item)
        worker._manager = Mock()
        worker._manager.get_current_session.return_value = session
        with patch("now_playing.matches_output", return_value=True) as match, \
                patch("now_playing.read_cover", new_callable=AsyncMock, return_value=b"pic") as cover:
            worker.track = await worker._read()
            self.assertEqual(worker.track, Track("Song", "Artist", "Album", b"pic"))
            self.assertIs(worker.track, await worker._read())
            cover.assert_awaited_once()
            match.return_value = False
            self.assertIsNone(await worker._read())
            match.return_value = True
            session.get_playback_info.return_value.playback_status = Status.PAUSED
            self.assertIsNone(await worker._read())

    async def test_spikes_cannot_drain_continuous_input(self):
        # One isolated 80 ms spike, then a series of higher peaks. Drive the
        # actual send loop with a deterministic clock and four silent sinks.
        ms = 0
        ring = engine.Ring(2)
        block = np.full((441, 2), 0.1, np.float32)
        e = engine.Engine.__new__(engine.Engine)
        e.clock = Obj(ts_now=lambda: ms * engine.RATE // 1000)
        e.capture = Obj(ring=ring, error=None)
        e.pinger = Obj(rtt=engine.Window(120))
        e.send_late = engine.Window(120)
        e.auto, e.now_playing, e.inject = True, None, {}
        e.buffer_target = e.buffer_ms = 60.0
        e.deadline_ms, e.underruns, e.level = 430.0, 0, 0.0
        counts = [0, 0, 0, 0]
        silent = bytes(engine.FPP * 4)

        def fake_output(i):
            async def send(payload):
                self.assertNotEqual(payload, silent)
                counts[i] += 1
            return Obj(online=True, lost=False, begin=lambda *_: None, send=send,
                       control=Obj(last_resend=float("-inf")))

        e.outputs = [fake_output(i) for i in range(4)]
        e._feedback = lambda _: None
        targets = {}

        async def step(seconds):
            nonlocal ms
            if ms >= 35_000:
                raise asyncio.CancelledError
            ms += round(seconds * 1000)
            if ms % 10 == 0:
                ring.write(block)
            if ms % 200 == 0:
                e.pinger.rtt.add({10400: 80, 15400: 95, 20400: 120}.get(ms, 3))
            if ms % 1000 == 0:
                targets[ms] = e.buffer_target

        loop = Obj(sleep=step, CancelledError=asyncio.CancelledError, ensure_future=lambda _: None)
        with patch.object(engine, "time", Obj(monotonic=lambda: ms/1000)), patch.object(engine, "asyncio", loop):
            with self.assertRaises(asyncio.CancelledError):
                await e._pump(engine.routing_matrix("quad", 2))
        self.assertEqual(targets[10000], targets[12000])
        self.assertGreater(e.buffer_ms, 80)
        self.assertEqual(e.underruns, 0)
        self.assertGreater(counts[0], 4000)
        self.assertEqual(len(set(counts)), 1)
