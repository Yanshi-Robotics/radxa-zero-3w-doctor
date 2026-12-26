# Radxa ZERO 3W Doctor

收到一块 **Radxa ZERO 3W 带排针 2+0 单板**，先核对 2 GB 内存、无板载 eMMC、已焊 40 针这三个条件。这个小工具在板上读取 Linux 提供的硬件信息，帮助发现发错型号、容量或配置的情况。

**软件无法证明原厂真伪**。 设备树由启动镜像提供，系统也可能看不到未启用的硬件。即使所有项目都相符，也要检查实物和来源。这是独立开发的规格核对工具。

## 快速运行

先断电检查板卡，再用自己写入的 [Radxa 官方系统](https://docs.radxa.com/zero/zero3/download)从 microSD 卡启动。按[供电说明](https://docs.radxa.com/zero/zero3/getting-started/preparation)给单板供电。请在板上的终端或连到这块板的 SSH 会话里执行，运行环境为 Linux 和 Python 3.8 或更高版本。

```sh
git clone --depth 1 https://github.com/Yanshi-Robotics/radxa-zero-3w-doctor.git
cd radxa-zero-3w-doctor
python3 -I -B doctor.py
```

板子没联网时，只需把 [doctor.py](doctor.py) 复制到板上，进入文件所在目录，执行最后一行。脚本只读本机信息，无需安装 Python 包或使用 sudo。运行时不联网，不写入板卡配置，也不输出序列号或 MAC 地址。

包装上有完整料号时，可加上 `--sku`。以下示例使用[瑞莎产品说明第 9 页](https://dl2.radxa.com/zero3/compliance/3w/TELEC/User%20Manual.pdf#page=9)列出的带针款。请替换为包装上实际印刷的料号。没有标签时省略这个选项。

```sh
python3 -I -B doctor.py --sku RS107-D2E0H1W15
```

同表中的 `RS107-D2E0H0W15` 也是 2 GB、无 eMMC，但排针位置留空。新批次的料号可能不同，查不到时请向瑞莎核对。

## 怎么看结果

| 退出码 | JSON 中的 verdict | 含义和下一步 |
|---|---|---|
| 0 | `consistent` | 可见信息与目标相符。继续检查排针、空焊位和来源。 |
| 1 | `mismatch` | 发现明确差异。核对包装与板号，用对应的官方系统复测，保留结果。 |
| 2 | `inconclusive` | 证据不足或读数矛盾。检查是否在目标板上运行，再核对镜像、驱动和内核设置。 |

先看每个项目。例如系统显示约 1.9 GiB 可用总内存，通常是因为内核和硬件预留了一部分内存。若设备树也给出接近 2 GiB 的地址范围，内存这一项可以相符。无线驱动还没加载时，整体验收仍需复核。结果有差异时优先返回 1。

## 实物还要查什么

1. 断电后对照[官方板卡介绍](https://docs.radxa.com/zero/zero3)，查看 PCB 正反面的 ZERO 3W 标识、板卡版本和 RK3566 丝印。比对包装、板卡与购买型号。
2. 从侧面看两排各 20 针是否焊好，检查弯针、焊点松脱和连锡。散装排针和空孔都不能直接插接扩展板。
3. 对照对应版本的板图查看 eMMC 焊位。系统没有发现 MMC 设备时，仍需确认实物是否空焊。内存容量有疑问时，核对内存芯片丝印和厂商资料。
4. 如果包装、板卡或读数对不上，保留照片和报告，向销售方或[瑞莎技术支持](https://docs.radxa.com/welcome)核实。提交照片前遮住个人信息。规格相符不能证明产地、销售渠道或整板功能正常。

## 检测依据

[瑞莎 ZERO 3 系列规格](https://docs.radxa.com/zero/zero3)和[产品料号表](https://dl2.radxa.com/zero3/compliance/3w/TELEC/User%20Manual.pdf#page=9)给出硬件配置。下表说明本工具怎样解读 Linux 读数。内存区间是工具的筛查规则，瑞莎没有在上述资料中规定这些阈值。

| 检查项 | 读取内容 | 判断方法 |
|---|---|---|
| 板型 | 设备树的 `model`、`compatible` | 对照 [Linux 的 ZERO 3W 设备树](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/rockchip/rk3566-radxa-zero-3w.dts)，查找完整的 `radxa,zero-3w` 和 `rockchip,rk3566` 标识。只有通用的 ZERO 3 名称不足以判断。 |
| 处理器 | `/proc/cpuinfo` | 核对 4 个在线的 Arm Cortex-A55 核心及 [CPU 标识](https://github.com/torvalds/linux/blob/master/arch/arm64/include/asm/cputype.h)。 |
| 内存 | [设备树内存区间](https://devicetree-specification.readthedocs.io/en/stable/devicenodes.html)和 [MemTotal](https://docs.kernel.org/filesystems/proc.html) | 按 1、2、4、8 GiB 四档对照。有效地址区间总和须为该档的 95% 到 100%，MemTotal 须达到该档的 75% 且不大于区间总和。缺项、重叠或矛盾时复核。不会遍历读写整颗内存。 |
| 存储 | Linux MMC 总线与块设备的 `type` | 找到 SD 且未发现 MMC 设备，符合从卡启动的常见配置。发现 MMC 设备时复查 eMMC。 |
| 无线 | 无线网卡及其 SDIO 总线标识 | 查找板载无线的佐证。USB 网卡不能替代。不同[无线模块](https://docs.radxa.com/en/zero/zero3/accessories/zero3w-antenna)和驱动可能暴露不同信息。 |
| 包装 | 可选的 `--sku` 输入 | 仅比对标签字符串，无法通过软件检查焊点或验证标签真伪。 |

## Agent quick run

Run on the board under a trusted Linux image. Python 3.8+ and the standard library are sufficient. This read-only check compares the visible hardware with the target configuration. It cannot establish authenticity.

```sh
python3 -I -B doctor.py --json
```

Read one JSON object on stdout, including for exit codes 1 and 2. See the [agent contract](AGENTS.md) for evidence fields, exit codes and required physical checks.

[License](LICENSE) · [Usage restrictions](NO_CLAUDE.md)
