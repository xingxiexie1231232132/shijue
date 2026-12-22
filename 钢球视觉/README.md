# 钢球视觉

面向电赛钢球位置观测与平衡装置的视觉、界面及图传项目。按运行平台维护独立版本，避免混用设备模型与驱动。

## 版本

| 版本 | 平台 | 来源 |
|---|---|---|
| [v1.0.0](./v1.0.0/) | MaixCAM Pro | 2026-07-31 高帧率图传版本 |
| [v1.1.0 / maixcam2使用版本](./v1.1.0/maixcam2使用版本/) | MaixCAM2 | 2026-08-01 独立平台图传版本 |

版本号为本仓库归档编号。两种硬件平台的源码、模型及配置独立保留。更早的双端草稿不重复入库。

## 目录导航

| 内容 | MaixCAM Pro | MaixCAM2 |
|---|---|---|
| 主程序 | [main.py](./v1.0.0/main.py) | [main.py](./v1.1.0/maixcam2使用版本/main.py) |
| 集中配置 | [config.py](./v1.0.0/config.py) | [config.py](./v1.1.0/maixcam2使用版本/config.py) |
| 视觉运行模块 | [vision_runtime.py](./v1.0.0/vision_runtime.py) | [vision_runtime.py](./v1.1.0/maixcam2使用版本/vision_runtime.py) |
| 图传与接收端 | [wireless_stream.py](./v1.0.0/wireless_stream.py) / [PC](./v1.0.0/pc_wireless_receiver.py) | [wireless_stream.py](./v1.1.0/maixcam2使用版本/wireless_stream.py) / [PC](./v1.1.0/maixcam2使用版本/pc_wireless_receiver.py) |
| 模型 | [models/](./v1.0.0/models/) | [models/](./v1.1.0/maixcam2使用版本/models/) |
| 原项目测试 | [本地测试/](./v1.0.0/本地测试/) | [本地测试/](./v1.1.0/maixcam2使用版本/本地测试/) |
| 转换工具 | [tools/](./v1.0.0/tools/) | [tools/](./v1.1.0/maixcam2使用版本/tools/) |

## 归档说明

- 各版本的 AXModel、CVIModel 权重与对应模型描述文件已经归档；内容相同的模型在 Git 中复用，重复压缩包与缓存不入库。
- 源码和原项目测试保留，公开副本已清除硬编码 Wi-Fi 凭据及个人电脑用户路径。设备配置需在本地填写。
- 标定数据来自原项目，实际环境可能不同。
- 本次核对源码语法、文件完整性与 README 链接，未进行实际硬件验证，也未声称全部测试通过。

[返回项目总览](../README.md)
