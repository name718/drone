"""Luckfox Pico Mini 1.8 寸 ST7735S 屏幕学习程序入口（阶段 A2/A3）。

用法示例：
  learning demo                  # 红 -> 绿 -> 蓝三原色 + 8 色测试彩条，并打印刷屏耗时
  learning color 255 128 0       # 整屏填充自定义 RGB 颜色
  learning image /tmp/photo.jpg  # 显示真彩色 JPG/PNG 照片
"""

from __future__ import annotations

import argparse
import sys
import time

from .st7735 import ST7735Config, ST7735Display


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Luckfox ST7735S 用户态驱动练习程序")
    parser.add_argument(
        "--speed",
        type=int,
        default=12_000_000,
        help="SPI 时钟频率 Hz（默认 12000000，杜邦飞线建议 4M~16M）",
    )
    parser.add_argument(
        "--no-blk",
        action="store_true",
        help="若屏幕 BLK 引脚直接接了 3V3 常亮而非 Pin 16，可加上此选项",
    )
    parser.add_argument(
        "--hold",
        type=float,
        default=0.0,
        help="绘制完成后保持程序驻留的秒数（默认 0，立即退出并保留屏幕当前显存内容）",
    )

    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("demo", help="三原色循环 + 8 色测试彩条")

    p_color = sub.add_parser("color", help="填充单一 RGB 颜色")
    p_color.add_argument("r", type=int)
    p_color.add_argument("g", type=int)
    p_color.add_argument("b", type=int)

    p_img = sub.add_parser("image", help="显示一张彩色图片 (JPG/PNG/RGB565)")
    p_img.add_argument("path", help="板端图片路径")

    sub.add_parser("bench", help="连续刷屏 20 帧测试 SPI 吞吐与真实 FPS")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    cmd = args.cmd or "demo"

    cfg = ST7735Config(
        spi_speed_hz=args.speed,
        blk_line=None if args.no_blk else 22,
    )

    print(
        f"[ST7735] 打开 {cfg.spi_dev} @ {cfg.spi_speed_hz / 1e6:.1f} MHz, "
        f"DC=line {cfg.dc_line}, RST=line {cfg.rst_line}, BLK={cfg.blk_line}"
    )

    with ST7735Display(cfg) as lcd:
        if cmd == "demo":
            for name, rgb in (("红 (RED)", (255, 0, 0)), ("绿 (GREEN)", (0, 255, 0)), ("蓝 (BLUE)", (0, 0, 255))):
                t0 = time.perf_counter()
                lcd.fill_color(*rgb)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                print(f"  全屏填充 {name}: {dt_ms:.1f} ms（等效 {1000.0 / dt_ms:.1f} FPS）")
                time.sleep(0.8)

            t0 = time.perf_counter()
            lcd.draw_color_bars()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            print(f"  绘制 8 色测试彩条 + 白框: {dt_ms:.1f} ms")
        elif cmd == "color":
            t0 = time.perf_counter()
            lcd.fill_color(args.r, args.g, args.b)
            print(f"已填充 RGB({args.r}, {args.g}, {args.b})，耗时 {(time.perf_counter() - t0) * 1000:.1f} ms")
        elif cmd == "image":
            stats = lcd.show_image(args.path)
            print(
                f"已显示图片 {args.path}："
                f"解码缩放 {stats.decode_ms:.1f} ms + "
                f"RGB565转换 {stats.convert_ms:.1f} ms + "
                f"SPI刷屏 {stats.spi_ms:.1f} ms = "
                f"总计 {stats.total_ms:.1f} ms"
            )
        elif cmd == "bench":
            frames = (
                b"\xF8\x00" * (cfg.width * cfg.height),  # 纯红
                b"\x07\xE0" * (cfg.width * cfg.height),  # 纯绿
                b"\x00\x1F" * (cfg.width * cfg.height),  # 纯蓝
            )
            n_frames = 20
            t0 = time.perf_counter()
            for i in range(n_frames):
                lcd.blit_rgb565(frames[i % len(frames)])
            elapsed = time.perf_counter() - t0
            avg_ms = (elapsed / n_frames) * 1000.0
            fps = n_frames / elapsed
            kbps = (cfg.width * cfg.height * 2 * n_frames) / elapsed / 1024.0
            print(
                f"SPI 连续刷屏 {n_frames} 帧完成：平均 {avg_ms:.1f} ms/帧，"
                f"实测 {fps:.1f} FPS，有效吞吐 {kbps:.0f} KB/s"
            )

        if args.hold > 0:
            print(f"保持驻留 {args.hold:.0f} 秒（Ctrl+C 可提前退出）...")
            try:
                time.sleep(args.hold)
            except KeyboardInterrupt:
                pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
