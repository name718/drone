# Luckfox Pico Mini + 1.8 寸 TFT 分阶段学习路线

> **硬件组合**：Luckfox Pico Mini B（Rockchip RV1103，128 MB SPI NAND + TF 卡槽，64 MB RAM） + 1.8 寸 ST7735S SPI 彩屏（128×160，RGB565）  
> **代码目录**：`luckfox_ros2_ws/src/luckfox_learning/`（Python 与 ROS 2 应用），后续系统裁剪配置与内核驱动源码将单独建目录归档  
> **学习主线**：围绕这一块 1.8 寸屏幕，完整打通嵌入式 Linux 全栈技能：**Python 工程 → Linux 外设与用户态驱动 → ROS 2 通信架构 → Linux 刷机与系统裁剪 → 设备树与内核驱动开发**。

---

## 学习原则

1. **单板单外设、最小闭环**：每次只聚焦一个层次，不引入额外外设干扰排查。
2. **先应用、再系统、后内核**：先不折腾几 GB 的 SDK，当天点亮屏幕并跑通 ROS 2 拿到正反馈；再搭建 SDK 学系统裁剪与刷机；最后顺理成章进入设备树和内核驱动开发。
3. **每课必有量化验收**：不只看“能跑”，还要记录刷新耗时、可用内存、镜像体积、冷启动秒数等真实数据。
4. **重视代码可读性与中文注释**：所有底层协议、寄存器、系统调用、裁剪项与驱动回调都写清“为什么这么做”。

---

## 阶段 A：Linux 外设基础与 Python 用户态驱动

**目标**：理解 Linux“一切皆文件”的设计哲学，不改内核即可通过标准设备节点点亮 1.8 寸彩屏并显示真彩照片。

| 编号 | 学习主题 | 关键技术点 | 实机验收标准 | 状态 |
| :---: | :--- | :--- | :--- | :---: |
| **A1** | 板端环境摸底与 SPI0 启用 | ADB 运维、`uname -a`、`luckfox-config`、`/dev/spidev*`、`/dev/gpiochip*`、ROS 2 环境检查 | 板上可见 `/dev/spidev0.0`，确认 `GPIO1_D2/D3` 未被其他外设占用 | 已完成 |
| **A2** | Linux 用户态 GPIO 与 SPI 系统调用 | 纯 Python `fcntl.ioctl` 调用 `SPI_IOC_MESSAGE`、现代 GPIO 字符设备（`gpiochip` ioctl，对比旧 `sysfs`）、`struct` 字节打包 | 编写独立驱动模块，屏幕依次全屏刷新红 / 绿 / 蓝三原色且颜色准确 | 已完成 |
| **A3** | 真彩照片显示与刷屏性能优化 | ST7735S 窗口设置（`CASET`/`RASET`/`RAMWR`）、RGB565 大端字节序、分块 SPI 传输（突破 `spidev` 4096B 缓冲限制） | 1.8 寸屏清晰显示 128×160 真彩色照片，测出整屏刷新耗时与等效 FPS | 待开始 |
| **A4** | 系统状态监控小屏（Python 综合） | 解析 `/proc/stat`、`/proc/meminfo`、`/sys/class/thermal`、点阵字体渲染与局部脏区刷新 | 屏幕实时展示 CPU、剩余内存、温度和运行时间，刷新平稳不闪烁 | 待开始 |

---

## 阶段 B：ROS 2 架构与 Python 节点开发

**目标**：把屏幕封装成标准 ROS 2 节点，掌握“硬件驱动层”与“业务逻辑层”解耦的机器人软件架构。

| 编号 | 学习主题 | 关键技术点 | 实机验收标准 | 状态 |
| :---: | :--- | :--- | :--- | :---: |
| **B1** | ROS 2 最小节点与部署闭环 | `rclpy.init` / `Node` / `Timer`、`ament_python`、`setup.py` 入口、`scripts/build.sh` 与 `scripts/deploy.sh` | 板上运行 `ros2 run luckfox_learning learning` 稳定输出周期日志 | 待开始 |
| **B2** | Topic 发布/订阅解耦 | `Publisher` / `Subscriber`、`std_msgs`、QoS 基础（Reliability / Depth）、回调与主循环分离 | `sys_monitor_node` 发布板卡状态，`tft_display_node` 订阅上屏；命令行 `ros2 topic pub` 可直接向屏幕发文字 | 待开始 |
| **B3** | Service 服务与 Parameter 参数 | `create_service`、动态参数 `declare_parameter` 与参数回调、并发访问保护 | `ros2 service call` 触发清屏/换图/切页；`ros2 param set` 实时调整旋转方向或刷新频率 | 待开始 |
| **B4** | 64 MB 小内存工程化与守护 | 监控 `MemAvailable`、防 OOM、Buildroot `/etc/init.d/` 开机自启与 `syslog` 日志 | 连续运行 10 分钟内存稳定无泄漏，服务可干净启停与开机自拉起 | 待开始 |

---

## 阶段 C：Linux 刷机与系统裁剪（SDK / Buildroot / Kernel）

**目标**：掌握嵌入式 Linux 完整启动链路、镜像构建、板级刷机与内核/根文件系统深度裁剪（同时为阶段 D 准备好内核编译与秒级刷写环境）。

| 编号 | 学习主题 | 关键技术点 | 实机验收标准 | 状态 |
| :---: | :--- | :--- | :--- | :---: |
| **C1** | 嵌入式 Linux 启动链与分区表 | `MaskROM → idblock(SPL) → U-Boot → Kernel + DTB → RootFS`、`env`/`boot`/`oem`/`userdata`/`rootfs` 分区布局、SPI NAND（128 MB）与 TF 卡启动区别、UBIFS/SquashFS 特点 | 能看懂板端 `dmesg`、`cat /proc/mtd`（或 `lsblk`）与 `cat /proc/cmdline`，画清本板完整启动流程图 | 待开始 |
| **C2** | 官方 SDK 编译与全量/单分区刷机 | 拉取 Luckfox Pico Linux SDK、`./build.sh lunch` 选型（Mini B SPI NAND / TF）、按 `BOOT` 进 MaskROM/Loader 模式、用刷机工具（`rkdeveloptool` / `upgrade_tool` / SocToolKit）完成整包烧录与**单刷 `boot.img`** | 成功从源码编出镜像并刷入板子正常开机，掌握仅重刷 `boot.img`（几秒完成内核/设备树更新） | 待开始 |
| **C3** | Linux 内核裁剪（Kernel `menuconfig`） | `make menuconfig` / `savedefconfig`、关闭无用子系统（无关网卡/蓝牙/文件系统/冗余驱动与调试项）、按需开启 `SPI_SPIDEV`、`GPIO_CDEV`、`FB_TFT` / `DRM_PANEL_MIPI_DBI`、`DYNAMIC_DEBUG` | 对比裁剪前后 `boot.img` 大小与内核启动时间，产出可复用的精简 `defconfig` | 待开始 |
| **C4** | Buildroot 根文件系统裁剪与启动优化 | Buildroot `menuconfig`、精简冗余软件包（只留 `python3` / `libgpiod` / `adb` / 必要工具）、清理 `/etc/init.d/` 无用自启服务、优化 `/userdata` 与只读根分区配合 | 量化对比裁剪前后：`rootfs` 体积减小、开机后 `MemAvailable` 可用内存显著提升、冷启动时间缩短，且阶段 A/B 功能全部正常 | 待开始 |

---

## 阶段 D：Linux 设备树与内核驱动开发实战

**目标**：依托阶段 C 搭好的 SDK 与单分区快刷能力，亲手把 ST7735S 从用户态 `spidev` 下沉为真正的 Linux 内核设备驱动。

| 编号 | 学习主题 | 关键技术点 | 实机验收标准 | 状态 |
| :---: | :--- | :--- | :--- | :---: |
| **D1** | 外部内核模块（LKM `.ko`）入门 | 交叉编译 `Makefile`、`module_init` / `module_exit`、`insmod` / `rmmod` / `lsmod` / `dmesg` | 自己编写编译的 `hello.ko` 成功加载进 Luckfox 内核并打印加载/卸载日志 | 待开始 |
| **D2** | 设备树（Device Tree）实战 | `.dts` / `.dtsi` 语法、`pinctrl` 引脚复用、`&spi0` 子节点、`compatible` 驱动匹配、`dc-gpios`/`reset-gpios` 描述符、查验 `/proc/device-tree` | 编译并单刷自定义 `.dtb`（`boot.img`），板端 `/proc/device-tree` 出现新增屏幕节点且引脚无冲突 | 待开始 |
| **D3** | 标准内核显示框架（`/dev/fb0`） | 启用内核自带 `fbtft` 或 `panel-mipi-dbi`、禁用冲突的 `spidev@0`、Linux Framebuffer 机制与 Python `mmap('/dev/fb0')` 零拷贝刷图 | 板上生成 `/dev/fb0`，通过 `mmap` 直接把真彩照片刷上屏，与阶段 A 用户态方案对比帧率与 CPU 占用 | 待开始 |
| **D4** | 手写极简 SPI 字符设备驱动（C） | `struct spi_driver`（`probe`/`remove`）、`gpiod_get`、`miscdevice`、`file_operations`（`open`/`write`/`unlocked_ioctl`）、`copy_from_user`、内核互斥锁 `mutex` | 手写 `my_st7735.ko` 注册 `/dev/my_st7735`，支持 `write()` 写整帧 RGB565、`ioctl()` 清屏与旋转 | 待开始 |
| **D5** | 全栈闭环：ROS 2 切换内核驱动后端 | 后端抽象接口（Strategy 模式），应用层与驱动层彻底解耦 | 将阶段 B 的 `tft_display_node` 后端从 `spidev` 无缝切到 `/dev/fb0` 或 `/dev/my_st7735`，上层 ROS 2 节点零改动通过测试 | 待开始 |

---

## 备忘：Luckfox Pico Mini B 硬件资源边界

- **存储与内存**：板载 128 MB SPI NAND + TF 卡槽，总内存 64 MB（系统可用约 33 MB）。这正是做 **阶段 C 系统裁剪** 极好的真实练手场景——裁剪省下的每几 MB 内存和 Flash 都能直接改善 ROS 2 运行余量。
- **无线能力**：Luckfox Pico Mini B 原生不含 Wi-Fi/蓝牙；开发期走 USB ADB 传输与调试，如需板端上网可使用 USB RNDIS 共享电脑网络。
