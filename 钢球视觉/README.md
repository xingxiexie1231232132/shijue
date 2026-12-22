# 钢球视觉

面向电赛钢球位置观测与平衡装置的 MaixCAM Pro 视觉、界面及图传项目。

## 版本

| 版本 | 来源及状态 |
|---|---|
| [v1.0.0](./v1.0.0/) | 首次入库；2026-07-31 MaixCAM Pro 高帧率图传版本，源码归档 |

版本号为仓库首次入库编号，而非原压缩包声明的发布号。更早的双端草稿未重复纳入。

## 目录导航

| 入口 | 职责 |
|---|---|
| [main.py](./v1.0.0/main.py) / [application.py](./v1.0.0/application.py) | 程序入口 |
| [vision_runtime.py](./v1.0.0/vision_runtime.py) | 视觉运行模块 |
| [config.py](./v1.0.0/config.py) | 集中配置 |
| [renderer.py](./v1.0.0/renderer.py) / [calibration.py](./v1.0.0/calibration.py) | 界面及标定模块 |
| [wireless_stream.py](./v1.0.0/wireless_stream.py) / [pc_wireless_receiver.py](./v1.0.0/pc_wireless_receiver.py) | 图传与接收端 |
| [models/](./v1.0.0/models/) | 模型描述文件（不包含权重） |
| [tools/](./v1.0.0/tools/) | 原项目模型转换工具源码 |
| [本地测试/](./v1.0.0/本地测试/) | 原项目测试源码 |

## 归档说明

- 保留原有源码结构及测试。公开副本已清除硬编码的无线网络凭据及本机用户目录；实际使用时需要填写自己的本地配置。
- 模型的 AXModel、CVIModel 权重和模型压缩包未纳入 Git；须使用有权分发或合法取得的对应权重。本次归档不是可直接运行的完整设备安装包。
- 标定数据为原项目参数示例；实际环境可能不同。
- 本次检查 Python 语法与仓库文件完整性，未运行依赖模型的测试，也未进行实机验证。

[返回项目总览](../README.md)
