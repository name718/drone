"""Linux GPIO 字符设备（/dev/gpiochipN）纯 Python 封装。

学习要点（为什么用 /dev/gpiochip 而不是老旧的 /sys/class/gpio）：
1. Linux 内核自 4.8 起将 /sys/class/gpio 标记为废弃接口，推荐统一使用字符设备 ABI（<linux/gpio.h>）。
2. 基于文件描述符 (fd) 管理引脚所有权：进程正常退出或崩溃时，内核会自动回收引脚，不会残留占用。
3. 支持在内核中记录 consumer 标签（如 "st7735"），便于通过 debugfs / gpioinfo 排查谁占用了引脚。
4. 零第三方依赖：仅使用 Python 标准库 fcntl + struct 直接与内核 ioctl 交互，方便看懂底层 ABI。
"""

from __future__ import annotations

import fcntl
import os
import struct
from dataclasses import dataclass

# === Linux <linux/gpio.h> v1 字符设备 ABI 常量（ARM32 / x86_64 通用） ===
# ioctl 编码规则：_IOWR(type=0xB4, nr, size)
# - struct gpiohandle_request 大小 = 64*4 + 4 + 64 + 32 + 4 + 4 = 364 (0x16C) 字节
#   GPIO_GET_LINEHANDLE_IOCTL = _IOWR(0xB4, 0x03, 364) = 0xC16CB403
# - struct gpiohandle_data 大小 = 64 字节
#   GPIOHANDLE_SET_LINE_VALUES_IOCTL = _IOWR(0xB4, 0x09, 64) = 0xC040B409
_GPIO_GET_LINEHANDLE_IOCTL = 0xC16CB403
_GPIOHANDLE_SET_LINE_VALUES_IOCTL = 0xC040B409

_GPIOHANDLE_REQUEST_OUTPUT = 1 << 1  # 请求将引脚配置为推挽输出


@dataclass(frozen=True)
class GpioPin:
    """描述一个 Linux gpiochip 引脚（例如 Rockchip GPIO1_D2 = gpiochip1 line 26）。"""

    chip_path: str  # 例如 "/dev/gpiochip1"
    line: int       # 芯片内偏移号：Group * 8 + Pin（A=0, B=1, C=2, D=3）
    label: str = "luckfox_learning"


class GpioOutput:
    """单路 GPIO 输出句柄（支持 with 上下文管理器自动释放 fd）。"""

    def __init__(self, pin: GpioPin, initial_value: int = 0) -> None:
        self._pin = pin
        self._line_fd: int = -1
        self._value: int = 1 if initial_value else 0

    def open(self) -> None:
        """向内核申请引脚并设置为输出模式，同时写入初始电平。"""
        if self._line_fd >= 0:
            return

        # 1. 打开 gpiochip 控制器节点
        chip_fd = os.open(self._pin.chip_path, os.O_RDWR)
        try:
            # 2. 按内核 struct gpiohandle_request 内存布局打包请求结构体：
            #    uint32_t lineoffsets[64]     (256 B)
            #    uint32_t flags               (  4 B)
            #    uint8_t  default_values[64]  ( 64 B)
            #    char     consumer_label[32]  ( 32 B)
            #    uint32_t lines               (  4 B)
            #    int      fd                  (  4 B，内核写入返回的新句柄)
            offsets = [0] * 64
            offsets[0] = self._pin.line
            defaults = bytearray(64)
            defaults[0] = self._value
            label_bytes = self._pin.label.encode("ascii", errors="ignore")[:31]

            req = bytearray(
                struct.pack(
                    "<64II64s32sIi",
                    *offsets,
                    _GPIOHANDLE_REQUEST_OUTPUT,
                    bytes(defaults),
                    label_bytes,
                    1,  # 本次申请 1 根引脚
                    0,  # fd 输出占位
                )
            )
            fcntl.ioctl(chip_fd, _GPIO_GET_LINEHANDLE_IOCTL, req, True)
            # 解包末尾的 int fd，即该引脚专属的操作句柄
            (self._line_fd,) = struct.unpack_from("<i", req, len(req) - 4)
            if self._line_fd < 0:
                raise OSError(f"申请 GPIO {self._pin.chip_path} line {self._pin.line} 失败")
        finally:
            # 拿到 line_fd 后即可关闭 chip_fd，引脚所有权由 line_fd 持有
            os.close(chip_fd)

    def set(self, high: bool | int) -> None:
        """设置输出电平：True/1 为高电平 (3.3V)，False/0 为低电平 (0V)。"""
        if self._line_fd < 0:
            raise RuntimeError("GPIO 尚未打开，请先调用 open() 或使用 with 语句")
        val = 1 if high else 0
        # struct gpiohandle_data 就是一个 64 字节数组，values[0] 对应我们申请的第 0 根线
        data = bytearray(64)
        data[0] = val
        fcntl.ioctl(self._line_fd, _GPIOHANDLE_SET_LINE_VALUES_IOCTL, data, True)
        self._value = val

    def close(self) -> None:
        """关闭句柄并把引脚归还给内核。"""
        if self._line_fd >= 0:
            os.close(self._line_fd)
            self._line_fd = -1

    def __enter__(self) -> "GpioOutput":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
