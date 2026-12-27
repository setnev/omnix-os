"""Hardware-free firmware protocol and safety tests. No USB or network access."""
from contextlib import nullcontext
from dataclasses import replace
import hashlib
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / ('console' if (root / 'console').is_dir() else 'system_files/usr/share/omnix/launcher/console')))
import dualsense_firmware as fw

PAD = fw.Controller('CA:00:00:00:12:34', 3, 0x0ce6, 11, 0x1107, 0x0580)
PLAN = fw.Check(PAD, 0x0630, 75)
CATALOG = {'FwUpdate000BLatestVersion': '0x0630'}


def sample():
    image = bytearray(bytes(range(256)) * (fw.SIZE // 256))
    struct.pack_into('<H', image, 0x62, PAD.pid)
    struct.pack_into('<I', image, 0x74, PAD.series)
    struct.pack_into('<H', image, 0x78, PLAN.latest)
    return bytes(image)


def progress(*args):
    pass


class FirmwareTests(unittest.TestCase):
    def test_report_model_and_series(self):
        for target, (pid, version, _) in fw.RELEASES.items():
            data = bytearray(64)
            data[0] = 0x20
            struct.pack_into('<HHI', data, 20, 3, target, PAD.hardware)
            struct.pack_into('<H', data, 44, version)
            got = fw.decode_info(data, PAD.address, 3, pid)
            self.assertEqual((got.series, got.version), (target, version))
            with self.assertRaises(fw.UpdateError):
                fw.decode_info(data, PAD.address, 3, 0x0df2 if pid == 0x0ce6 else 0x0ce6)
            for invalid in (data[:46], bytes(64), data[:22] + bytes(2) + data[24:]):
                with self.assertRaises(fw.UpdateError):
                    fw.decode_info(invalid, PAD.address, 3, pid)

    def test_catalogue_shape(self):
        self.assertEqual(fw.latest(CATALOG, 11), 0x0630)
        for bad in [None, 630, '0x0000', '0x123', '0x0123/../', '0x0641.json', '0xFGGG']:
            with self.assertRaises(fw.UpdateError):
                fw.latest({'FwUpdate000BLatestVersion': bad}, 11)
        for bad in (b'invalid JSON', b'[]', b'42'):
            with patch.object(fw, 'fetch', return_value=bad), self.assertRaises(fw.UpdateError):
                fw.catalogue()

    def test_offline_check_is_read_only(self):
        device = Mock()
        device.info.return_value = PAD
        device.battery.return_value = 95
        with patch.object(fw, 'connect', return_value=nullcontext(device)) as connect, \
             patch.object(fw, 'fetch', side_effect=fw.UpdateError('offline')):
            checked = fw.check(PAD.address)
        connect.assert_called_once_with(PAD.address)
        device.send.assert_not_called()
        self.assertEqual((checked.pad, checked.blocked()), (PAD, 'offline'))

    def test_image_tamper_size_model_and_target(self):
        image = sample()
        release = (PAD.pid, PLAN.latest, hashlib.sha256(image).hexdigest())
        with patch.dict(fw.RELEASES, {11: release}):
            fw.validate(image, PAD.pid, 11, PLAN.latest)
            for offset in (0x62, 0x74, 0x78, -1):
                corrupt = bytearray(image)
                corrupt[offset] ^= 1
                with self.assertRaisesRegex(fw.UpdateError, 'Checksum' if offset == -1 else 'does not match'):
                    fw.validate(corrupt, PAD.pid, 11, PLAN.latest)
            for data in (image[:-1], image + b'!'):
                with self.assertRaises(fw.UpdateError):
                    fw.validate(data, PAD.pid, 11, PLAN.latest)
            with self.assertRaises(fw.UpdateError):
                fw.validate(image, PAD.pid, 4, PLAN.latest)  # same PID and version, wrong hardware

    def test_battery(self):
        for raw, expected in ((0x20, 100), (0x14, 45), (0x15, 55), (0x0a, 100),
                              (0x0f, None), (0xa5, None), (0xb9, None), (0xff, None)):
            sample = b'\1' + bytes(52) + bytes([raw]) + bytes(10)
            self.assertEqual(fw.battery_percent(sample), expected)
            self.assertIsNone(fw.battery_percent(sample[:-1]))

    def test_refuse_unsafe_plans_before_download(self):
        with patch.object(fw, 'fetch') as fetch, patch.object(fw, 'connect') as connect:
            for plan in (replace(PLAN, pad=replace(PAD, bus=5)), replace(PLAN, battery=45),
                         replace(PLAN, battery=None), replace(PLAN, latest=PAD.version),
                         replace(PLAN, latest=PAD.version-1), replace(PLAN, latest=0x0699)):
                with self.assertRaises(fw.UpdateError):
                    fw.install(plan, progress)
            fetch.assert_not_called()
            connect.assert_not_called()

    def test_virtual_missing_and_ambiguous(self):
        for address in ('02:00:4F:4D:58:01', '', 'port', '00:00:00:00:00:00'):
            with self.assertRaises(fw.UpdateError):
                fw.nodes(address)
        for candidates in (set(), {(5, PAD.pid, '/dev/fake')},
                           {(3, PAD.pid, '/dev/fake1'), (3, PAD.pid, '/dev/fake2')}):
            with patch.object(fw, 'nodes', return_value=candidates), patch.object(fw.os, 'open') as opened:
                with self.assertRaises(fw.UpdateError), fw.connect(PAD.address, writing=True):
                    pass
                opened.assert_not_called()

    def test_recheck_before_write(self):
        device = Mock()
        with patch.object(fw, 'connect', return_value=nullcontext(device)), \
             patch.object(fw, 'catalogue', return_value=CATALOG), patch.object(fw, 'download', return_value=sample()):
            for pad in (replace(PAD, hardware=1), replace(PAD, version=0x0630), replace(PAD, address='different'),
                        replace(PAD, series=4), PAD):
                device.info.return_value = pad
                device.battery.return_value = 15
                with self.assertRaises(fw.UpdateError):
                    fw.install(PLAN, progress)
            device.send.assert_not_called()

    def test_stop_on_catalog_change(self):
        with patch.object(fw, 'catalogue', return_value={'FwUpdate000BLatestVersion': '0x0999'}), \
             patch.object(fw, 'download') as download, self.assertRaises(fw.UpdateError):
            fw.install(PLAN, progress)
        download.assert_not_called()

    def test_status_codes_and_timeout(self):
        device = Mock()
        with patch.object(fw.time, 'sleep', lambda _: None):
            for phase, pending in ((0, 4), (0, 16), (1, 1), (1, 16), (2, 16)):
                device.feature.side_effect = [bytes([245, phase, pending, 0]), bytes([245, phase, 0, 0])]
                fw.wait_status(device, phase)
            for phase, code in ((0, 1), (0, 2), (1, 4), (2, 4), (2, 1), (2, 255)):
                device.feature.side_effect = [bytes([245, phase, code, 0])]
                with self.assertRaises(fw.UpdateError):
                    fw.wait_status(device, phase)
            for raw in (b'', b'\xf5', b'\xf5\1\0\0', b'\0\0\0\0'):
                device.feature.side_effect = [raw]
                with self.assertRaises(fw.UpdateError):
                    fw.wait_status(device, 0)
            device.feature.side_effect = [bytes([245, 1, 1, 0])]
            with patch.object(fw.time, 'monotonic', side_effect=[1, 60]), self.assertRaises(fw.UpdateError):
                fw.wait_status(device, 1)

    def test_full_transfer_and_verify_rejection(self):
        image = sample()
        frames = []
        device = Mock()
        device.send = frames.append
        device.feature.side_effect = lambda *args: bytes([245, frames[-1][1], 3 if frames[-1][1] == 1 else 0, 0])
        with patch.object(fw.time, 'sleep', lambda _: None):
            fw.transfer(device, image, progress)
        self.assertEqual(len(frames), 16682)
        self.assertEqual(device.feature.call_count, 16677)
        self.assertTrue(all(len(r)==64 and r[0]==244 and r[2]<=57 and not any(r[3+r[2]:]) for r in frames))
        self.assertEqual([r[2] for r in frames[:5]], [57, 57, 57, 57, 28])
        self.assertEqual(b''.join(r[3:3+r[2]] for r in frames if r[1]==0), image[:256])
        self.assertEqual(b''.join(r[3:3+r[2]] for r in frames if r[1]==1), image)
        self.assertEqual([r[2] for r in frames[5:-2]], ([57]*574 + [50])*29)
        self.assertEqual(frames[-2:], [fw.packet(2), fw.packet(3)])
        frames.clear()
        device.feature.side_effect = [bytes([245, 0, 0, 0]), bytes([245, 1, 2, 0])]
        with patch.object(fw.time, 'sleep', lambda _: None), self.assertRaises(fw.UpdateError):
            fw.transfer(device, image, progress)
        self.assertEqual(len(frames), 6)  # no retry and no finalize

    def test_readback_requires_same_controller_and_new_version(self):
        device = Mock()
        updated = replace(PAD, version=PLAN.latest)
        device.info.side_effect = [replace(updated, hardware=0x1111), PAD, updated]
        with patch.object(fw, 'connect', return_value=nullcontext(device)), patch.object(fw.time, 'sleep', lambda _: None):
            self.assertEqual(fw.readback(PAD, PLAN.latest), updated)
            self.assertEqual(device.info.call_count, 3)
            with patch.object(fw.time, 'monotonic', side_effect=[0, 61]), self.assertRaises(fw.UpdateError):
                fw.readback(PAD, PLAN.latest)


if __name__ == '__main__':
    unittest.main()
