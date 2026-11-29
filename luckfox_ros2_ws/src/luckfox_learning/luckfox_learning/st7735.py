"""1.8 寸 ST7735S TFT 彩屏（128×160, RGB565）Linux 用户态驱动。

硬件接线对应（见 doc/02-Luckfox与ST7735S接线规范.md）：
- SCLK / MOSI / CS -> /dev/spidev0.0 (SPI0_M0: Pin 7 / 8 / 6)
- DC               -> /dev/gpiochip1 line 26 (GPIO1_D2, Pin 14)
- RST              -> /dev/gpiochip1 line 27 (GPIO1_D3, Pin 15)
- BLK (可选)        -> /dev/gpiochip1 line 22 (GPIO1_C6, Pin 16；若直连 3V3 可设为 None)
"""

from __future__ import annotations

import array
import time
from dataclasses import dataclass
from pathlib import Path

from .linux_gpio import GpioOutput, GpioPin
from .linux_spi import SpiDevice

# === ST7735S 常用命令字 ===
_CMD_SWRESET = 0x01  # 软件复位
_CMD_SLPOUT = 0x11   # 退出休眠
_CMD_NORON = 0x13    # 正常显示模式
_CMD_INVOFF = 0x20   # 关闭反色
_CMD_DISPON = 0x29   # 打开显示输出
_CMD_CASET = 0x2A    # 设置列地址范围 (X)
_CMD_RASET = 0x2B    # 设置行地址范围 (Y)
_CMD_RAMWR = 0x2C    # 开始写入显存像素数据
_CMD_MADCTL = 0x36   # 扫描方向与 RGB/BGR 色彩顺序
_CMD_COLMOD = 0x3A   # 像素颜色位宽（0x05 = 16-bit RGB565）


@dataclass(frozen=True)
class ST7735Config:
    """ST7735S 硬件连接与显示参数配置。"""

    spi_dev: str = "/dev/spidev0.0"
    spi_speed_hz: int = 12_000_000  # 杜邦飞线建议 8~16 MHz，稳定后再往上探
    gpio_chip: str = "/dev/gpiochip1"
    dc_line: int = 26               # GPIO1_D2 (Pin 14)
    rst_line: int = 27              # GPIO1_D3 (Pin 15)
    blk_line: int | None = 22       # GPIO1_C6 (Pin 16)；若 BLK 直接接 3V3 可置 None
    width: int = 128
    height: int = 160
    offset_x: int = 0
    offset_y: int = 0
    # MADCTL (0x36) 位域：[MY MX MV ML RGB MH 0 0]
    # 0xC0 = MY=1, MX=1, RGB=0（实屏确认这块 ST7735S 为 RGB 顺序；写成 0xC8(BGR) 会导致红蓝互换）
    madctl: int = 0xC0


@dataclass(frozen=True)
class RenderStats:
    """单帧图片渲染的分阶段耗时统计（用于定位 CPU 与 SPI 瓶颈）。"""

    decode_ms: float   # 图片解码与缩放耗时
    convert_ms: float  # RGB888 -> RGB565 转换耗时
    spi_ms: float      # SPI 刷屏传输耗时

    @property
    def total_ms(self) -> float:
        return self.decode_ms + self.convert_ms + self.spi_ms


# === 预计算字节序交换后的 RGB565 查表（嵌入式纯 Python 性能优化实战） ===
# 原理：
# 1. 标准大端 RGB565 两个字节为：
#      hi = (R & 0xF8) | (G >> 5)
#      lo = ((G & 0x1C) << 3) | (B >> 3)
# 2. Luckfox (ARMv7) 是小端 CPU，array('H') 存一个 16 位无符号数时，低字节在低地址、高字节在高地址。
#    因此我们把 hi 放到低 8 位、lo 放到高 8 位：word = hi | (lo << 8)
#    调用 array('H').tobytes() 导出的内存字节顺序直接就是大端 [hi, lo]，省掉一次 byteswap！
# 3. 结合 256 项预计算 tuple 查表 + zip(raw[0::3], raw[1::3], raw[2::3])，
#    在 RV1103 上比逐像素位运算循环快约 3.4 倍（208 ms -> 60 ms）。
_R565_BE_LUT = tuple(x & 0xF8 for x in range(256))
_G565_BE_LUT = tuple(((x & 0xE0) >> 5) | ((x & 0x1C) << 11) for x in range(256))
_B565_BE_LUT = tuple((x & 0xF8) << 5 for x in range(256))


def rgb888_to_rgb565_be(r: int, g: int, b: int) -> bytes:
    """将单个 24 位 RGB888 像素转为 2 字节大端 RGB565（SPI 传输高字节在前）。"""
    value = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | ((b & 0xF8) >> 3)
    return bytes(((value >> 8) & 0xFF, value & 0xFF))


def rgb888_bytes_to_rgb565_be(raw: bytes) -> bytes:
    """将整帧连续 RGB888 字节流高效转换为大端 RGB565 字节流。"""
    r_lut = _R565_BE_LUT
    g_lut = _G565_BE_LUT
    b_lut = _B565_BE_LUT
    words = array.array(
        "H",
        (r_lut[r] | g_lut[g] | b_lut[b] for r, g, b in zip(raw[0::3], raw[1::3], raw[2::3])),
    )
    return words.tobytes()


class ST7735Display:
    """ST7735S 用户态驱动主类（支持 with 语句自动回收 SPI 与 GPIO 句柄）。"""

    def __init__(self, cfg: ST7735Config | None = None) -> None:
        self.cfg = cfg or ST7735Config()
        self._spi = SpiDevice(self.cfg.spi_dev, max_speed_hz=self.cfg.spi_speed_hz)
        self._dc = GpioOutput(GpioPin(self.cfg.gpio_chip, self.cfg.dc_line, "st7735_dc"), 0)
        self._rst = GpioOutput(GpioPin(self.cfg.gpio_chip, self.cfg.rst_line, "st7735_rst"), 1)
        self._blk = (
            GpioOutput(GpioPin(self.cfg.gpio_chip, self.cfg.blk_line, "st7735_blk"), 0)
            if self.cfg.blk_line is not None
            else None
        )

    def open(self) -> None:
        """打开底层设备并执行 ST7735S 硬件复位与寄存器初始化。"""
        self._spi.open()
        self._dc.open()
        self._rst.open()
        if self._blk is not None:
            self._blk.open()
        self._init_panel()
        self.set_backlight(True)

    def close(self) -> None:
        """关闭背光（可选保留画面时可不关）并释放所有内核文件描述符。"""
        self._spi.close()
        self._dc.close()
        self._rst.close()
        if self._blk is not None:
            self._blk.close()

    def __enter__(self) -> "ST7735Display":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def set_backlight(self, on: bool) -> None:
        """控制屏幕背光引脚（若 BLK 直连 3V3 则为空操作）。"""
        if self._blk is not None:
            self._blk.set(1 if on else 0)

    def _write_cmd(self, cmd: int, data: bytes = b"") -> None:
        """发送一条 ST7735S 命令及其可选参数字节。

        SPI 协议关键时序：
        - DC=0 表示本次 SPI 发送的是命令字；
        - DC=1 表示本次 SPI 发送的是命令参数或显存像素数据。
        因为本类使用的是同步阻塞 ioctl，切换 DC 前内核已确保上一包 SPI 全部发完。
        """
        self._dc.set(0)
        self._spi.write(bytes((cmd,)))
        if data:
            self._dc.set(1)
            self._spi.write(data)

    def _init_panel(self) -> None:
        """按 ST7735S 数据手册执行硬件复位与上电初始化序列。"""
        # 1. 硬件复位脉冲：高 -> 低 50ms -> 高 120ms，确保内部电荷泵与逻辑完全复位
        self._rst.set(1)
        time.sleep(0.01)
        self._rst.set(0)
        time.sleep(0.05)
        self._rst.set(1)
        time.sleep(0.12)

        # 2. 软件复位并退出休眠模式
        self._write_cmd(_CMD_SWRESET)
        time.sleep(0.15)
        self._write_cmd(_CMD_SLPOUT)
        time.sleep(0.12)

        # 3. 帧率、电源偏置与 Gamma 曲线（ST7735S 1.8 寸屏标准推荐参数）
        init_seq: tuple[tuple[int, bytes], ...] = (
            (0xB1, bytes((0x01, 0x2C, 0x2D))),  # 正常模式帧率控制
            (0xB2, bytes((0x01, 0x2C, 0x2D))),  # 空闲模式帧率控制
            (0xB3, bytes((0x01, 0x2C, 0x2D, 0x01, 0x2C, 0x2D))),
            (0xB4, bytes((0x07,))),             # 显示反相控制
            (0xC0, bytes((0xA2, 0x02, 0x84))),  # 电源控制 1
            (0xC1, bytes((0xC5,))),             # 电源控制 2
            (0xC2, bytes((0x0A, 0x00))),        # 电源控制 3
            (0xC3, bytes((0x8A, 0x2A))),        # 电源控制 4
            (0xC4, bytes((0x8A, 0xEE))),        # 电源控制 5
            (0xC5, bytes((0x0E,))),             # VCOM 偏压控制
            (_CMD_INVOFF, b""),                 # 关闭显示反色
            (_CMD_MADCTL, bytes((self.cfg.madctl,))),  # 方向与 BGR 像素顺序
            (_CMD_COLMOD, bytes((0x05,))),             # 16-bit RGB565
            (
                0xE0,  # 正极性 Gamma 校正
                bytes((0x02, 0x1C, 0x07, 0x12, 0x37, 0x32, 0x29, 0x2D,
                       0x29, 0x25, 0x2B, 0x39, 0x00, 0x01, 0x03, 0x10)),
            ),
            (
                0xE1,  # 负极性 Gamma 校正
                bytes((0x03, 0x1D, 0x07, 0x06, 0x2E, 0x2C, 0x29, 0x2D,
                       0x2E, 0x2E, 0x37, 0x3F, 0x00, 0x00, 0x02, 0x10)),
            ),
        )
        for cmd, payload in init_seq:
            self._write_cmd(cmd, payload)

        # 4. 进入正常显示模式并点亮屏幕
        self._write_cmd(_CMD_NORON)
        time.sleep(0.01)
        self._write_cmd(_CMD_DISPON)
        time.sleep(0.05)

    def set_window(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """设置接下来要写入的显存矩形区域 [x0..x1] × [y0..y1]（闭区间）。"""
        xs = x0 + self.cfg.offset_x
        xe = x1 + self.cfg.offset_x
        ys = y0 + self.cfg.offset_y
        ye = y1 + self.cfg.offset_y
        self._write_cmd(_CMD_CASET, bytes((xs >> 8, xs & 0xFF, xe >> 8, xe & 0xFF)))
        self._write_cmd(_CMD_RASET, bytes((ys >> 8, ys & 0xFF, ye >> 8, ye & 0xFF)))
        self._write_cmd(_CMD_RAMWR)

    def blit_rgb565(
        self,
        rgb565_data: bytes | bytearray | memoryview,
        x: int = 0,
        y: int = 0,
        w: int | None = None,
        h: int | None = None,
    ) -> None:
        """将大端 RGB565 字节流直接刷入指定窗口区域。"""
        width = self.cfg.width if w is None else w
        height = self.cfg.height if h is None else h
        expected = width * height * 2
        if len(rgb565_data) != expected:
            raise ValueError(f"RGB565 数据长度应为 {expected} 字节，实际 {len(rgb565_data)} 字节")
        self.set_window(x, y, x + width - 1, y + height - 1)
        self._dc.set(1)
        self._spi.write(rgb565_data)

    def fill_color(self, r: int, g: int, b: int) -> None:
        """整屏填充单一 RGB 颜色（用于色彩校验与清屏）。"""
        pixel = rgb888_to_rgb565_be(r, g, b)
        frame = pixel * (self.cfg.width * self.cfg.height)
        self.blit_rgb565(frame)

    def draw_color_bars(self) -> None:
        """绘制 8 色水平彩条 + 白色 1 像素外框，一眼校验偏移量、方向和 R/G/B 顺序。"""
        colors = (
            (255, 0, 0),      # 红
            (0, 255, 0),      # 绿
            (0, 0, 255),      # 蓝
            (255, 255, 0),    # 黄
            (0, 255, 255),    # 青
            (255, 0, 255),    # 品红
            (255, 255, 255),  # 白
            (0, 0, 0),        # 黑
        )
        w, h = self.cfg.width, self.cfg.height
        band_h = h // len(colors)
        white = rgb888_to_rgb565_be(255, 255, 255)
        buf = bytearray(w * h * 2)

        for y in range(h):
            color_idx = min(y // band_h, len(colors) - 1)
            px = rgb888_to_rgb565_be(*colors[color_idx])
            row = bytearray(px * w)
            # 顶部/底部/左右画 1 像素白框，若屏幕边缘被裁切或偏移可立刻看出来
            if y == 0 or y == h - 1:
                row[:] = white * w
            else:
                row[0:2] = white
                row[(w - 1) * 2 : w * 2] = white
            buf[y * w * 2 : (y + 1) * w * 2] = row

        self.blit_rgb565(buf)

    def show_pil_image(self, image) -> RenderStats:
        """将已准备好的 PIL.Image（RGB）转换并刷入屏幕，返回各阶段耗时。"""
        from PIL import Image, ImageOps

        t0 = time.perf_counter()
        if image.mode != "RGB" or image.size != (self.cfg.width, self.cfg.height):
            image = ImageOps.fit(
                image.convert("RGB"),
                (self.cfg.width, self.cfg.height),
                method=Image.Resampling.BILINEAR,
            )
        raw = image.tobytes()
        t1 = time.perf_counter()

        rgb565 = rgb888_bytes_to_rgb565_be(raw)
        t2 = time.perf_counter()

        self.blit_rgb565(rgb565)
        t3 = time.perf_counter()

        return RenderStats(
            decode_ms=(t1 - t0) * 1000.0,
            convert_ms=(t2 - t1) * 1000.0,
            spi_ms=(t3 - t2) * 1000.0,
        )

    def show_image(self, image_path: str | Path) -> RenderStats:
        """显示 JPG/PNG 图片或预转换的 .rgb565 原始帧文件，返回分阶段耗时。"""
        path = Path(image_path)

        # 如果传入的是预转换好的裸 .rgb565 文件，零解码零转换直接刷屏（最快）
        if path.suffix.lower() == ".rgb565":
            t0 = time.perf_counter()
            data = path.read_bytes()
            t1 = time.perf_counter()
            self.blit_rgb565(data)
            t2 = time.perf_counter()
            return RenderStats(
                decode_ms=(t1 - t0) * 1000.0,
                convert_ms=0.0,
                spi_ms=(t2 - t1) * 1000.0,
            )

        from PIL import Image

        t0 = time.perf_counter()
        with Image.open(path) as img:
            img.load()
            t1 = time.perf_counter()
            stats = self.show_pil_image(img)
        return RenderStats(
            decode_ms=(t1 - t0) * 1000.0 + stats.decode_ms,
            convert_ms=stats.convert_ms,
            spi_ms=stats.spi_ms,
        )
