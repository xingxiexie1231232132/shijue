# 黑白柱识别

基于双阈值分屏 + 线性回归的柱体巡线检测。RGB-LAB 动态取色 + 形态过滤 + ROI 内最小二乘中轴线拟合。

| 版本 | 核心能力 |
|---|---|
| [v1.0.0 — 双色巡线](./v1.0.0/) | 左/右独立取色 + 分屏二值化 + blob.code() 区分 + 线性回归拟合 + 按钮防抖 |
| [v1.1.0 — MaixCAM2 YOLO 版](./v1.1.0/) | K 题视觉建图与路径规划；新增独立源码模块 |

## v1.0.0 快速开始

1. 将 main.py 和 gui.py 拷贝到 MaixCam
2. 按取阈值进入取色模式，点左半屏取色1(黑柱)，点右半屏取色2(白柱)
3. 再次按取阈值退出，自动拟合巡线

## v1.0.0 文件结构

- `main.py`：主程序。
- `gui.py`：界面与触摸交互。

## v1.1.0 文件入口

| 文件 | 职责 |
|---|---|
| [app.yaml](./v1.1.0/app.yaml) | 原项目元数据，版本 1.1.0 |
| [main.py](./v1.1.0/main.py) | 主程序 |
| [vision.py](./v1.1.0/vision.py) / [yolo.py](./v1.1.0/yolo.py) | 视觉相关模块 |
| [planner.py](./v1.1.0/planner.py) / [state.py](./v1.1.0/state.py) | 规划与状态模块 |
| [ui.py](./v1.1.0/ui.py) / [canvas.py](./v1.1.0/canvas.py) | 界面模块 |
| [uart_link.py](./v1.1.0/uart_link.py) / [protocol.py](./v1.1.0/protocol.py) | 通讯模块 |
| [models/bwz_yolo11.mud](./v1.1.0/models/bwz_yolo11.mud) | 模型描述文件 |

该版本针对 MaixCAM2。源码、元数据、模型描述文件，以及对应的 NPU 与 VNPU AXModel 权重均已归档。请保持同一版本的模型文件配套。原源码中关于参考项目 Auto_Hide_Car 的版权注记保留。尚未在设备上验证本次归档。

[返回项目总览](../README.md)
