# MaaPlugin

该项目实现PlayCover Plugin支持MaaEnd控制终末地游戏，理论上只要支持MaaTools协议的客户端都能使用。无需安装fork后魔改PlayCover版本，只需安装最新版PlayCover。

当前实现主要将 [hguandl/PlayTools](https://github.com/hguandl/PlayTools)（`MaaTools` 分支）里的 **MaaTools 控制端点**
打包成一个 PlayCover「用户插件」dylib。装上之后，游戏进程会在 `127.0.0.1:1717` 上提供 MaaTools v4 协议，MaaEnd（或任何同协议的客户端）
选 `PlayCover` 控制器即可直接截图、点击。

## 快速开始

从github release处下载插件[MaaPlugin.dylib](https://github.com/baislsl/maa-playcover-plugin/releases)后，

### 方案1 从Playcover里添加插件
1. PlayCover终末地游戏 **设置 → 杂项 → 自定义插件 → Add…** 选中 `MaaPlugin.dylib`

### 方案2 启动游戏时指定导入插件（以MaaEnd为例）
1. MaaEnd选择 **添加任务  → 前置程序**
2. 前置程序**程序路径**填`/usr/bin/open`，**附加参数**填`-a '明日方舟:终末地.app' --env 'DYLD_INSERT_LIBRARIES=/path_to_dylib/MaaPlugin.dylib'`，替换`path_to_dylib`为插件保存目录

启动游戏后观察游戏标题栏，出现地址如`[localhost:1717]`就是安装成功了，确认端口和MaaEnd连接设置的端口保持一致。

## 终末地 Metal 实验分支

默认沿用 UIKit 修复。可在启动游戏时增加 `--env MAATOOLS_METAL=1`，让国服终末地优先从 Metal drawable 获取 `SCRN` 帧。MaaEnd 的控制器配置无需改变。关闭游戏并去掉该环境变量即可恢复默认行为。

[实测对比](docs/capture-benchmark.md) · [复测方法](Tests/Capture/README.md)

## 为什么不再需要魔改PlayCover

PlayCover 自带用户自定义插件机制（设置 → 杂项 → 自定义插件），PlayTools 会把插件 dylib `dlopen`
进游戏进程。因此：

- **不需要** hguandl 的 PlayCover fork；
- **不需要** 改动上游 PlayCover 或 PlayTools；
- 协议实现复用上游源码，实验分支增加了终末地的 Metal 截图支持。

## 架构

```
MaaEnd ──TCP (MaaTools v4)──► 游戏进程 (Mac Catalyst)
                               │
                               ├─ PlayTools (PlayCover 注入)
                               │    └─ dlopen Frameworks/UserPlugins/MaaPlugin.dylib
                               │         ├─ Core/   协议服务端与 Metal 抓帧
                               │         ├─ Shim/   适配层
                               │         └─ 截图与触控: UIKit / SCK / CGWindowList / PTFakeMetaTouch
                               │
                               └─ 本插件不修改游戏二进制与 PlayCover 本体
```

| 组成 | 作用 |
| --- | --- |
| `Sources/MaaPlugin/Core/` | 基于上游的 MaaTools 协议服务端与 Metal 抓图 |
| `Sources/MaaPlugin/Shim/` | 让上述代码脱离 PlayTools 独立运行的适配层 |
| `Sources/MaaPlugin/*.m/.swift` | 插件入口（`dlopen` 构造函数 → 启动服务） |

## 关键技术

- **协议原样复用**：保留 MaaTools v4 的命令和帧格式（见
  [docs/upstream-diff.md](docs/upstream-diff.md)）。
- **截图**：macOS 27.3 及以上的国服终末地默认用 UIKit 截取游戏视图，解决窗口截图只返回底色的问题。
  其他情况使用 ScreenCaptureKit 裁掉标题栏，必要时退回 `CGWindowListCreateImage`。
- **尺寸与朝向**：以 PlayCover 配置的窗口尺寸 + 游戏自身 `uiBounds` 对齐 `nativeBounds`，解决
  `inverseScreenValues` 导致的宽高翻转。
- **触控**：运行时调用注入的 PlayTools `PTFakeMetaTouch`（解析一次并缓存 IMP），不复制实现。
- **配置**：不改 PlayCover 的设置，开关全部走环境变量（`MAATOOLS_ENABLE / PORT / METAL / DEBUG`，均有默认值）；只从 PlayCover 自己的 plist 读窗口尺寸用于朝向判定。
- **零侵入**：插件自启动（ObjC constructor），不修改游戏二进制与 PlayCover 本体。

## 文档

| 文档 | 内容 |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | 组件划分、请求流程、截图与触控实现细节 |
| [docs/protocol.md](docs/protocol.md) | MaaTools v4 协议：握手、帧格式、命令表 |
| [docs/build.md](docs/build.md) | build.sh / Xcode 两种构建方式、产物与验证 |
| [docs/upstream-diff.md](docs/upstream-diff.md) | 与上游源码的对应关系、补丁内容、为何不直接链接 PlayTools |
| [docs/troubleshooting.md](docs/troubleshooting.md) | 日志开关、常见现象与排查方法 |

## 其他

- **License：AGPL-3.0**（协议与抓图代码来自 PlayTools），见 [LICENSE](LICENSE)。
