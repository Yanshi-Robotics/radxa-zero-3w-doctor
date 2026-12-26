#!/usr/bin/env python3
"""Offline Linux inspection for the Radxa ZERO 3W, 2 GB, no eMMC, 40-pin header."""
# SPDX-License-Identifier: LicenseRef-MITNC-1.0

import argparse
import json
import re
import sys
from pathlib import Path

VERSION = "0.1.0"
TARGET = "Radxa ZERO 3W / RK3566 / 2 GB / no eMMC / pre-soldered 40-pin"
SKU = "RS107-D2E0H1W15"
MIB = 1 << 20
EXITS = {"consistent": 0, "mismatch": 1, "inconclusive": 2}
LABELS = {"consistent": "规格相符", "mismatch": "发现差异", "inconclusive": "需复核"}
MANUAL = ["check_pcb_and_chip_markings", "inspect_40_pin_solder_joints",
          "inspect_empty_emmc_footprint", "verify_provenance_with_vendor"]


def read(path):
    """Missing and unreadable properties both mean unavailable evidence."""
    try:
        return path.read_bytes()
    except OSError:
        return b""


def entries(path):
    try:
        return list(path.iterdir())
    except OSError:
        return []


def result(status, reason, **observed):
    return {"status": status, "reason": reason, "observed": observed}


def board(dt):
    model = read(dt / "model").rstrip(b"\0").strip().lower()
    tokens = read(dt / "compatible").rstrip(b"\0").split(b"\0")
    names = {b"radxa zero 3w": "3W", b"radxa zero 3e": "3E", b"radxa zero 3": "3"}
    name = names.get(model, "unknown")
    w = b"radxa,zero-3w" in tokens
    e = b"radxa,zero-3e" in tokens
    soc = b"rockchip,rk3566" in tokens
    others = any(re.fullmatch(rb"rockchip,rk[0-9]+[a-z]*", t)
                 and t != b"rockchip,rk3566" for t in tokens)
    facts = dict(model=name, zero_3w=w, zero_3e=e, rk3566=soc, other_soc=others)
    if e or name == "3E":
        return result("mismatch", "zero_3e_detected", **facts)
    if others and not soc:
        return result("mismatch", "different_soc", **facts)
    if others or not (w and soc and name in ("3W", "3")):
        return result("inconclusive", "check_device_tree", **facts)
    return result("consistent", "zero_3w_rk3566", **facts)


def cpu(root):
    data = read(root / "proc/cpuinfo")
    cores = re.findall(rb"^processor\s*:\s*(\d+)\s*$", data, re.M)
    ids = re.findall(rb"^CPU implementer\s*:\s*(0x[\da-fA-F]+)\s*$", data, re.M)
    parts = re.findall(rb"^CPU part\s*:\s*(0x[\da-fA-F]+)\s*$", data, re.M)
    arm = all(int(r, 16) == 0x41 for r in ids)
    a55 = all(int(r, 16) == 0xD05 for r in parts)
    facts = dict(online=len(set(cores)), a55_ids=sum(int(v, 16) == 0xD05 for v in parts))
    if not arm or not a55 or (parts and len(set(cores)) > 4):
        return result("mismatch", "different_cpu", **facts)
    if len(set(cores)) == len(cores) == len(ids) == len(parts) == 4:
        return result("consistent", "four_cortex_a55", **facts)
    return result("inconclusive", "check_online_cores_and_ids", **facts)


def ram_bytes(dt):
    """Sum enabled root memory ranges, rejecting broken or overlapping banks."""
    addr, size = (read(dt / key) for key in ("#address-cells", "#size-cells"))
    if len(addr) != 4 or len(size) != 4:
        return None
    a, s = (4 * int.from_bytes(v, "big") for v in (addr, size))
    if a not in (4, 8) or s not in (4, 8):
        return None
    ranges = []
    for node in entries(dt):
        if node.name != "memory" and not node.name.startswith("memory@"):
            continue
        status = read(node / "status").rstrip(b"\0")
        if status == b"disabled":
            continue
        if status not in (b"", b"ok", b"okay"):
            return None
        if read(node / "device_type").rstrip(b"\0") != b"memory":
            return None
        reg = read(node / "reg")
        if not reg or len(reg) % (a + s):
            return None
        for i in range(0, len(reg), a + s):
            base = int.from_bytes(reg[i:i+a], "big")
            length = int.from_bytes(reg[i+a:i+a+s], "big")
            if length == 0 or base + length > (1 << (8 * a)):
                return None
            ranges.append((base, base + length))
    ranges.sort()
    if not ranges or any(x[1] > y[0] for x, y in zip(ranges, ranges[1:])):
        return None
    return sum(end - start for start, end in ranges)


def memory(dt, root):
    installed = ram_bytes(dt)
    match = re.search(rb"^MemTotal:\s+(\d{1,12}) kB\s*$", read(root / "proc/meminfo"), re.M)
    usable = int(match[1]) * 1024 if match else None
    facts = dict(dt_bytes=installed, memtotal_bytes=usable)
    if not installed or not usable:
        return result("inconclusive", "missing_or_invalid_ram_evidence", **facts)
    # Conservative local screening bands. Linux excludes reserved memory.
    for gib in (1, 2, 4, 8):
        nominal = gib * 1024 * MIB
        if (95 * nominal <= 100 * installed <= 100 * nominal
                and 75 * nominal <= 100 * usable <= 100 * installed):
            status = "consistent" if gib == 2 else "mismatch"
            return result(status, "ram_size_class", gib=gib, **facts)
    return result("inconclusive", "check_reservations_or_image", **facts)


def storage(root):
    devices = entries(root / "sys/bus/mmc/devices")
    devices += [p / "device" for p in entries(root / "sys/block")
                if re.fullmatch(r"mmcblk\d+", p.name)]
    types = {read(dev / "type").strip() for dev in devices}
    facts = dict(sd_visible=b"SD" in types, mmc_visible=b"MMC" in types)
    if b"MMC" in types:
        return result("mismatch", "mmc_visible_on_zero_emmc_target", **facts)
    if b"SD" in types and types <= {b"SD", b"SDIO", b"SDcombo"}:
        return result("consistent", "sd_visible_no_mmc_detected", **facts)
    return result("inconclusive", "check_mmc_enumeration", **facts)


def wifi(root):
    for interface in entries(root / "sys/class/net"):
        if not any((interface / item).exists() for item in ("wireless", "phy80211")):
            continue
        if re.search(rb"^MODALIAS=sdio:", read(interface / "device/uevent"), re.M):
            return result("consistent", "sdio_wifi_visible")
    return result("inconclusive", "check_sdio_wifi_driver")


def packaging(sku):
    code = sku.strip().upper()
    if code == SKU:
        return result("consistent", "label_matches_reference")
    if re.fullmatch(r"RS107-D[1248]E(?:0|8|16|32|64)H[01]W15", code):
        return result("mismatch", "different_catalog_variant")
    return result("inconclusive", "verify_label_revision")


def inspect(root=Path("/"), sku=None):
    dt = root / "sys/firmware/devicetree/base"
    if not dt.is_dir():
        dt = root / "proc/device-tree"
    checks = {"board": board(dt), "cpu": cpu(root), "memory": memory(dt, root),
              "storage": storage(root), "wifi": wifi(root)}
    if sku is not None:
        checks["label"] = packaging(sku)
    states = {c["status"] for c in checks.values()}
    verdict = "mismatch" if "mismatch" in states else (
        "inconclusive" if "inconclusive" in states else "consistent")
    return {"schema_version": 1, "tool_version": VERSION, "target": TARGET,
            "verdict": verdict, "exit_code": EXITS[verdict], "checks": checks,
            "authenticity": "unverified", "manual_checks": MANUAL}


def human(report):
    checks = report["checks"]
    print(TARGET)
    print("检测结果　" + LABELS[report["verdict"]])
    hints = {
        "board": "核对板名和系统镜像中的设备树，区分 3W 与 3E",
        "cpu": "核对四个 Cortex-A55 核心是否在线",
        "memory": "核对内存型号、系统镜像及保留内存",
        "storage": "核对 eMMC 焊位，确认系统识别 microSD",
        "wifi": "核对板载无线芯片及 SDIO 驱动",
        "label": "按瑞莎料号表复核包装上的完整型号",
    }
    titles = {"board": "板型", "cpu": "处理器", "memory": "内存",
              "storage": "存储", "wifi": "无线", "label": "包装料号"}
    for key, item in checks.items():
        info = item["observed"]
        if key == "board":
            soc = "RK3566" if info["rk3566"] else "未确认 RK3566"
            detail = "型号 {}，{}".format(info["model"], soc)
        elif key == "cpu":
            detail = "在线 {} 核，识别到 {} 个 Cortex-A55".format(info["online"], info["a55_ids"])
        elif key == "storage":
            detail = "SD {}，MMC {}".format(*("可见" if info[k] else "未检出"
                                           for k in ("sd_visible", "mmc_visible")))
        elif key == "wifi":
            detail = "识别到 SDIO 无线网卡" if item["status"] == "consistent" else "未识别到 SDIO 无线网卡"
        elif key == "memory":
            detail = "，".join("{} {} MiB".format(k, round(v / MIB, 1)) if v
                              else k + " 未知" for k, v in
                              [("设备树", info["dt_bytes"]), ("系统可用总量", info["memtotal_bytes"])])
        else:
            detail = "对照料号 " + SKU
        print("{}　{}　{}".format(titles[key], LABELS[item["status"]], detail))
        if item["status"] != "consistent":
            print("  → " + hints[key])
    print("请目检板号、芯片、40 针焊点与 eMMC 空焊位。软件无法鉴定真伪，来源存疑请联系瑞莎。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--json", action="store_true", help="Emit a single JSON report")
    parser.add_argument("--sku", help="Optional part number from the package, not a serial number")
    args = parser.parse_args()
    report = inspect(sku=args.sku)
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        human(report)
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
