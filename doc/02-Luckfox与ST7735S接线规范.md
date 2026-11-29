# Luckfox Pico Mini B ↔ 1.8 寸 ST7735S TFT 接线规范

> **适用阶段**：阶段 A（用户态 SPI）、阶段 B（ROS 2 控屏）、阶段 C（Linux 刷机与系统裁剪）、阶段 D（设备树与内核驱动）全程共用本套接线，**全过程无需改线**。  
> **目标屏幕**：1.8 寸 TFT LCD（ST7735S 驱动，128×160，RGB565，8 Pin SPI 模块）  
> **目标开发板**：Luckfox Pico Mini B（Rockchip RV1103，22 Pin 排针）

---

## 1. 开发板物理针脚方向约定

**芯片面朝向你，Type-C USB 口朝上，CSI 摄像头座朝下**：
- **左排（从上到下）**：`Pin 1` → `Pin 11`
- **右排（从下到上）**：`Pin 12` → `Pin 22`

```text
          [ Type-C USB ]
  Pin 1  VBUS (5V)     Pin 22  1V8 OUT  <-- 严禁接 3.3V!
  Pin 2  GND           Pin 21  GND
  Pin 3  3V3 OUT       Pin 20  GPIO4_C1 <-- 1.8V 电平域，严禁接 3.3V!
  Pin 4  UART2_TX      Pin 19  ...
  Pin 5  UART2_RX      Pin 18  ...
  Pin 6  SPI0_CS0_M0   Pin 17  GPIO1_C7
  Pin 7  SPI0_CLK_M0   Pin 16  GPIO1_C6 (可选: TFT BLK)
  Pin 8  SPI0_MOSI_M0  Pin 15  GPIO1_D3 (TFT RST)
  Pin 9  SPI0_MISO_M0  Pin 14  GPIO1_D2 (TFT DC)
  Pin 10 UART4_RX      Pin 13  UART3_RX
  Pin 11 UART4_TX      Pin 12  UART3_TX
          [ CSI 座子 ]
```

---

## 2. 完整接线表（Pin-to-Pin）

共 **8 根线**（若 `BLK` 直接并到 `3V3` 常亮，则仅占 5 个信号脚 + 电源地）：

| ST7735S 丝印 | Luckfox 物理针号 | SoC 引脚名 | 复用功能 / 方向 | Linux 编号（sysfs / gpiochip / 设备树） | 说明 |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **GND** | **Pin 2** 或 **Pin 21** | `GND` | 电源地 | — | 公共参考地 |
| **VCC** | **Pin 3** | `3V3 OUT` | 3.3V 电源输出 | — | 给屏幕芯片与背光供电 |
| **SCL / SCLK** | **Pin 7** | `GPIO1_C1` | `SPI0_CLK_M0` | `#49` / `gpiochip1 line 17` / `&spi0m0_clk` | SPI0 硬件时钟 |
| **SDA / MOSI** | **Pin 8** | `GPIO1_C2` | `SPI0_MOSI_M0` | `#50` / `gpiochip1 line 18` / `&spi0m0_mosi` | SPI0 主出从入数据线 |
| **CS** | **Pin 6** | `GPIO1_C0` | `SPI0_CS0_M0` | `#48` / `gpiochip1 line 16` / `&spi0m0_cs0` | SPI0 硬件片选（`/dev/spidev0.0`） |
| **DC / A0** | **Pin 14** | `GPIO1_D2` | 普通 GPIO 输出 | `#58` / `gpiochip1 line 26` / `<&gpio1 RK_PD2 ...>` | 低电平=命令，高电平=像素数据 |
| **RES / RST** | **Pin 15** | `GPIO1_D3` | 普通 GPIO 输出 | `#59` / `gpiochip1 line 27` / `<&gpio1 RK_PD3 ...>` | 低电平硬件复位，正常工作拉高 |
| **BLK / LED** | **Pin 3 (`3V3`)** *(推荐先常亮)*<br>或 **Pin 16 (`GPIO1_C6`)** | `3V3` 或 `GPIO1_C6` | 常亮供电 或 GPIO 输出 | 若接 Pin 16：`#54` / `gpiochip1 line 22` / `<&gpio1 RK_PC6 ...>` | 阶段 A 建议先接 3V3 常亮减少排查变量；后续可改接 Pin 16 做软件开关背光 |

> **Linux GPIO 编号换算公式（Rockchip 通用，驱动学习必记）**：  
> - `sysfs 全局编号 = Bank × 32 + Group × 8 + Pin`（`A=0, B=1, C=2, D=3`）  
>   例如 `GPIO1_D2` = `1×32 + 3×8 + 2 = 58`  
> - `gpiochip` 芯片内偏移：`gpiochip<Bank>` 的 `line = Group × 8 + Pin`  
>   例如 `GPIO1_D2` = `gpiochip1` 的 `line 26`

---

## 3. 选脚理由与电气防烧红线

### 为什么选这几个脚？
- **使用原生硬件 `SPI0_M0`（Pin 6 / 7 / 8）**：支持高带宽硬件 SPI 与 DMA，同时兼容用户态 `/dev/spidev0.0`、内核 `fbtft` 和自写 `spi_driver`。
- **避开系统调试口**：未占用 `Pin 4 / 5`（`UART2` 调试串口）。
- **避开预留串口**：未占用 `Pin 10 / 11`（`UART4_M1`）和 `Pin 12 / 13`（`UART3_M1`），以后如果重新接入 STM32 或 ESP32 串口通信，无需改屏线。
- **MISO（Pin 9, `GPIO1_C3`）不接**：ST7735S 是单向只写屏幕，不需要读回数据线。

### 电气防烧红线（接线前必核对）
1. **严禁触碰 1.8V 域引脚**：`Pin 20 (GPIO4_C1 / ADC_IN1)` 与 `Pin 22 (1V8 OUT)` 为 **1.8V 电平域**，接入 3.3V 信号或电源会烧毁芯片内部 IO 单元。
2. **严禁反接 VCC 与 GND**：断电接线，核对完红线（`Pin 3 -> VCC`）和黑线（`Pin 2/21 -> GND`）后再插 USB 上电。
3. **杜邦线尽量短**：飞线超过 15~20 cm 时，SPI 速率建议先从 **4 MHz ~ 8 MHz** 起步验证显示稳定，再逐步往上拉高（15~24 MHz）。

---

## 4. ST7735S 已验证屏幕参数速查

在驱动编写（阶段 A 用户态与阶段 C 内核态）时直接复用以下已验证参数：
- **分辨率**：`128 × 160`（竖屏）
- **颜色格式**：16 位 **RGB565**（`COLMOD` 命令 `0x3A` 写 `0x05`，SPI 传输高字节在前 / 大端序）
- **显示方向与色彩顺序**：`MADCTL` 命令 `0x36` 写 `0xC0`（竖屏、RGB 顺序；`bit3=0` 为 RGB，`bit3=1` 即 `0xC8` 会红蓝互换）
- **显存偏移**：`OFFSET_X = 0`，`OFFSET_Y = 0`
- **SPI 模式**：`Mode 0`（`CPOL=0, CPHA=0`）

---

## 5. 上电后板端自检命令（阶段 A1 准备）

连上 Luckfox USB 后，在 Ubuntu 终端依次核对：

```bash
# 1. 确认 ADB 已识别到板子
adb devices

# 2. 查看内核版本、内存与现有 SPI/GPIO 设备节点
adb shell 'uname -a && free -m && ls -l /dev/spidev* /dev/gpiochip* /dev/fb* 2>/dev/null'

# 3. 检查 Python 与 ROS 2 环境路径
adb shell 'python3 --version && ls -la /userdata'
```

> 若板上尚未出现 `/dev/spidev0.0`，通过 `adb shell luckfox-config` 进入外设配置开启 `SPI0`（注意确认 `GPIO1_D2`、`GPIO1_D3` 未被其他复用外设占用）后重启即可。
