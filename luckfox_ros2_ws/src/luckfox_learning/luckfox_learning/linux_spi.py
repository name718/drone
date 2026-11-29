"""Linux SPI 用户态设备（/dev/spidevX.Y）纯 Python 封装。

学习要点：
1. 在 Linux 中，启用内核 spidev 驱动后，SPI 总线会被抽象成字符设备 /dev/spidev0.0。
2. 通过 fcntl.ioctl() 向内核下发配置（模式、位宽、时钟频率）以及传输请求（SPI_IOC_MESSAGE）。
3. 内核 spidev 默认单次传输缓冲区上限为 4096 字节（/sys/module/spidev/parameters/bufsiz），
   因此大块显存数据（如 128x160x2 = 40960 字节）必须分片传输。
4. 使用 ctypes 获取 bytes/bytearray/memoryview 的真实内存地址，避免无谓的数据拷贝。
"""

from __future__ import annotations

import ctypes
import fcntl
import os
import struct

# === Linux <linux/spi/spidev.h> ioctl 常量 ===
# SPI_IOC_MAGIC = 'k' (0x6B)
_SPI_IOC_WR_MODE = 0x40016B01           # _IOW('k', 1, uint8_t)
_SPI_IOC_WR_BITS_PER_WORD = 0x40016B03  # _IOW('k', 3, uint8_t)
_SPI_IOC_WR_MAX_SPEED_HZ = 0x40046B04   # _IOW('k', 4, uint32_t)
# struct spi_ioc_transfer 固定为 32 字节（64 位对齐），单条消息传输命令：
# SPI_IOC_MESSAGE(1) = _IOW('k', 0, 32) = 0x40206B00
_SPI_IOC_MESSAGE_1 = 0x40206B00


class SpiDevice:
    """/dev/spidevX.Y 轻量级同步发送封装（适用于 ST7735S 等单向写屏幕）。"""

    def __init__(
        self,
        dev_path: str = "/dev/spidev0.0",
        max_speed_hz: int = 12_000_000,
        mode: int = 0,
        bits_per_word: int = 8,
        chunk_size: int = 4096,
    ) -> None:
        self.dev_path = dev_path
        self.max_speed_hz = max_speed_hz
        self.mode = mode
        self.bits_per_word = bits_per_word
        self.chunk_size = chunk_size
        self._fd: int = -1

    def open(self) -> None:
        """打开 spidev 设备并配置模式、位宽和最高时钟频率。"""
        if self._fd >= 0:
            return
        self._fd = os.open(self.dev_path, os.O_RDWR)
        try:
            fcntl.ioctl(self._fd, _SPI_IOC_WR_MODE, struct.pack("<B", self.mode))
            fcntl.ioctl(
                self._fd, _SPI_IOC_WR_BITS_PER_WORD, struct.pack("<B", self.bits_per_word)
            )
            fcntl.ioctl(
                self._fd, _SPI_IOC_WR_MAX_SPEED_HZ, struct.pack("<I", self.max_speed_hz)
            )
        except Exception:
            self.close()
            raise

    def write(self, data: bytes | bytearray | memoryview) -> None:
        """将任意长度字节流按 chunk_size 自动分片经 SPI 硬件 DMA/FIFO 发出。"""
        if self._fd < 0:
            raise RuntimeError("SPI 设备尚未打开，请先调用 open() 或使用 with 语句")

        total = len(data)
        if total == 0:
            return

        # 统一转为可读字节缓冲区，借助 ctypes 拿到连续内存首地址传给内核 struct spi_ioc_transfer
        buf = (ctypes.c_ubyte * total).from_buffer_copy(data)
        base_addr = ctypes.addressof(buf)

        offset = 0
        while offset < total:
            n = min(self.chunk_size, total - offset)
            # struct spi_ioc_transfer (32 bytes):
            #   u64 tx_buf, u64 rx_buf, u32 len, u32 speed_hz,
            #   u16 delay_usecs, u8 bits_per_word, u8 cs_change,
            #   u8 tx_nbits, u8 rx_nbits, u8 word_delay_usecs, u8 pad
            xfer = struct.pack(
                "<QQIIHBBBBBB",
                base_addr + offset,  # tx_buf 指针
                0,                   # rx_buf = NULL（只写不读）
                n,                   # 本次传输字节数（<= 4096）
                self.max_speed_hz,   # 时钟频率
                0,                   # delay_usecs
                self.bits_per_word,  # 8 bit
                0,                   # cs_change
                0,                   # tx_nbits
                0,                   # rx_nbits
                0,                   # word_delay_usecs
                0,                   # pad
            )
            fcntl.ioctl(self._fd, _SPI_IOC_MESSAGE_1, xfer)
            offset += n

    def close(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> "SpiDevice":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
