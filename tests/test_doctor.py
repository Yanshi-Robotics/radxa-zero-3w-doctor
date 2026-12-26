"""Synthetic Linux files only. No physical board or network required."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

import doctor


class BoardTest(unittest.TestCase):
    def put(self, path, data):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dt = self.root / "sys/firmware/devicetree/base"
        self.put(self.dt / "model", b"Radxa ZERO 3W\0")
        self.put(self.dt / "compatible", b"radxa,zero-3w\0rockchip,rk3566\0")
        for key in ["#address-cells", "#size-cells"]:
            self.put(self.dt / key, struct.pack(">I", 2))
        self.node = self.dt / "memory@200000"
        self.put(self.node / "device_type", b"memory\0")
        self.ram(2)
        self.put("proc/cpuinfo", b"".join(
            b"processor\t: %d\nCPU implementer\t: 0x41\nCPU part\t: 0xd05\n\n" % n
            for n in range(4)) + b"Serial\t: PRIVATE_SERIAL\n")
        self.sd = self.root / "sys/bus/mmc/devices/mmc1:0001/type"
        self.put(self.sd, b"SD\n")
        self.wlan = self.root / "sys/class/net/wlan0"
        (self.wlan / "phy80211").mkdir(parents=True)
        self.put(self.wlan / "device/uevent", b"DRIVER=test\nMODALIAS=sdio:example\n")

    def ram(self, gib):
        self.put(self.node / "reg", struct.pack(">QQ", 2 << 20, (gib << 30) - (2 << 20)))
        self.put("proc/meminfo", b"MemTotal:  %d kB\nMemAvailable: 40 kB\n" %
                 ((gib << 20) - 100000))

    def verify(self, verdict, sku=None):
        report = doctor.inspect(self.root, sku)
        self.assertEqual(report["verdict"], verdict, report)
        self.assertEqual(report["exit_code"], {"consistent": 0, "mismatch": 1,
                                               "inconclusive": 2}[verdict])
        self.assertEqual(report["authenticity"], "unverified")
        self.assertIn("inspect_40_pin_solder_joints", report["manual_checks"])
        self.assertNotIn("PRIVATE_SERIAL", json.dumps(report))
        return report["checks"]

    def test_target_with_small_boot_reservation(self):
        self.assertEqual(self.verify("consistent")["memory"]["observed"]["gib"], 2)

    def test_generic_model_with_specific_compatible_and_proc_fallback(self):
        self.put(self.dt / "model", b"Radxa ZERO 3\0")
        self.dt.rename(self.root / "proc/device-tree")
        self.verify("consistent")

    def test_3e_and_conflicting_identifiers(self):
        self.put(self.dt / "compatible", b"radxa,zero-3e\0rockchip,rk3566\0")
        self.verify("mismatch")
        self.put(self.dt / "model", b"Radxa ZERO 3E\0")
        self.verify("mismatch")

    def test_ambiguous_compatibles(self):
        for value in [b"", b"radxa,zero3\0rockchip,rk3566\0",
                      b"radxa,zero-3w-other\0rockchip,rk3566\0",
                      b"radxa,zero-3w\0rockchip,rk3566\0rockchip,rk3588\0"]:
            self.put(self.dt / "compatible", value)
            self.verify("inconclusive")

    def test_wrong_soc(self):
        self.put(self.dt / "compatible", b"radxa,zero-3w\0rockchip,rk3588\0")
        self.verify("mismatch")

    def test_unknown_model(self):
        self.put(self.dt / "model", b"PRIVATE_SERIAL\0")
        self.verify("inconclusive")

    def test_other_sizes(self):
        for n in (1, 4, 8):
            self.ram(n)
            self.assertEqual(self.verify("mismatch")["memory"]["observed"]["gib"], n)

    def test_unusable_memtotal(self):
        for data in [b"", b"MemTotal: 4096000 kB", b"MemTotal: 1200000 kB"]:
            self.put("proc/meminfo", data)
            self.verify("inconclusive")

    def test_only_memtotal_is_not_enough(self):
        (self.node / "reg").unlink()
        self.verify("inconclusive")

    def test_disjoint_banks_and_disabled_spare(self):
        self.put(self.node / "reg", struct.pack(">QQQQ", 0, 1 << 30, 1 << 32, 1 << 30))
        self.put(self.dt / "memory@0/status", b"disabled\0")
        self.verify("consistent")

    def test_invalid_dt_ranges(self):
        for data in [b"", b"\0" * 15, b"\0" * 16,
                     struct.pack(">QQQQ", 0, 1 << 30, 128, 1 << 30)]:
            self.put(self.node / "reg", data)
            self.verify("inconclusive")

    def test_one_cell_addresses_and_multiple_nodes(self):
        for key in ["#address-cells", "#size-cells"]:
            self.put(self.dt / key, struct.pack(">I", 1))
        self.put(self.node / "reg", struct.pack(">II", 2 << 20, (1 << 30) - (2 << 20)))
        self.put(self.dt / "memory@40000000/device_type", b"memory\0")
        self.put(self.dt / "memory@40000000/reg", struct.pack(">II", 1 << 30, 1 << 30))
        self.verify("consistent")

    def test_cpu_evidence(self):
        path = self.root / "proc/cpuinfo"
        data = path.read_bytes()
        for key in (b"0x41", b"0xd05"):
            self.put(path, data.replace(key, b"0x01", 1))
            self.verify("mismatch")
        self.put(path, data.split(b"processor\t: 3")[0])
        self.verify("inconclusive")

    def test_emmc_overrides_other_missing_evidence(self):
        self.put("sys/block/mmcblk2/device/type", b"MMC\n")
        self.sd.unlink()
        self.put("proc/cpuinfo", b"")
        self.verify("mismatch")

    def test_no_card_or_unknown_storage_type(self):
        self.sd.unlink()
        self.verify("inconclusive")
        self.put("sys/block/mmcblk0/device/type", b"SD\n")
        self.verify("inconclusive")  # One of the bus devices is still unidentified.
        self.sd.parent.rmdir()
        self.verify("consistent")
        self.put(self.sd, b"unknown\n")
        self.verify("inconclusive")

    def test_external_wifi_or_driver_missing(self):
        for value in [b"MODALIAS=usb:v0123", b""]:
            self.put(self.wlan / "device/uevent", value)
            self.verify("inconclusive")

    def test_label(self):
        self.verify("consistent", " rs107-d2e0h1w15 ")
        self.verify("mismatch", "RS107-D2E0H0W15")
        self.verify("mismatch", "RS107-D2E16H1W15")
        self.verify("inconclusive", "PRIVATE_SERIAL")

    def test_empty_system(self):
        self.assertEqual(doctor.inspect(self.root / "missing")["exit_code"], 2)

    def test_cli_json(self):
        cmd = [sys.executable, "-I", "-B", doctor.__file__, "--json"]
        run = subprocess.run(cmd, capture_output=True, check=False)
        self.assertEqual(run.stderr, b"")
        report = json.loads(run.stdout)
        self.assertEqual(report["schema_version"], 1)
        self.assertIn(run.returncode, [0, 1, 2])
        self.assertEqual(report["exit_code"], run.returncode)


if __name__ == "__main__":
    unittest.main()
