# 架构与实现

## 组件

```
Sources/MaaPlugin/
├── MaaPluginEntry.swift        插件入口（constructor 调用 MaaPluginStart）
├── PluginBootstrap.m           __attribute__((constructor)) → 主队列 → 启动
├── MaaPlugin-Bridging-Header.h 暴露 ObjC 头给 Swift
├── MaaAppKit.h/.m              AppKit 桥（标题/退出），符号运行时解析
├── Core/                       原样保留的上游实现
│   ├── MaaTools.swift          MaaTools v4 服务端（TCP、协议解析、截图缓冲）
│   ├── MetalCapture.swift      Metal 帧缓冲池 / 状态机
│   ├── ArknightsMetalCapture.swift  Metal drawable 抓取（hook 安装）
│   └── MetalCaptureHook.h/.m   CAMetalLayer / MTLCommandBuffer swizzle
└── Shim/                       脱离 PlayTools 的适配层
    ├── PlaySettingsShim.swift  PlaySettings.shared（读 PlayCover per-app plist）
    ├── AKInterfaceShim.swift   AKInterface.shared（窗口/截图/标题/结束进程）
    ├── PlayInputShim.swift     PlayInput.touchQueue
    ├── ToucherShim.swift       Toucher.touchcam（转调 PTFakeMetaTouch）
    └── MaaPluginDebug.swift    MAATOOLS_DEBUG=1 才启用的日志
```

## 加载与启动

1. PlayCover 把插件 dylib 复制到 `游戏.app/Frameworks/UserPlugins/`，PlayTools 启动时对该目录下所有
   `*.dylib` 执行 `dlopen`（`UserPluginLoader.swift`）。
2. `PluginBootstrap.m` 的 constructor 把 `MaaPluginStart()` 投递到主队列。
3. 入口读取 `PlaySettings`（可选地安装 Metal hook），调用 `MaaTools.shared.initialize()`。
4. `initialize()` 轮询 `AKInterface.screenMetrics`，直到参数稳定，然后开始在配置端口监听 TCP。
5. 监听就绪后把 `[localhost:<port>]` 追加到窗口标题，方便客户端确认地址。

启动会多等约 2–3 秒：`screenMetrics` 要求 `UIScreen.nativeBounds` 连续 1 秒不变（PlayTools 的
`UIScreen` swizzle 在插件加载后才生效），没有配置窗口尺寸时还要求窗口 frame 稳定 1 秒。

## 请求处理

`MaaTools` 是 `@MainActor` 的，每个连接一个串行任务：

```
握手（MAA\0 → OKAY）
  └─ 循环：读 2 字节长度 → 读 payload → 按前 4 字节 magic 分发
        SCRN  → 可选 Metal 抓帧，失败或关闭时 await AKInterface.windowImage() → 绘制到 SIZE 缓冲 → 回 u32 长度 + RGBA
        BGR   → 同上，转 BGR888 后回头部 + 数据
        TUCH  → PlayInput.touchQueue.async → Toucher.touchcam
        SIZE/VERN/BNDL/RECT → 立即回
        TERM  → 结束进程
```

协议细节见 [protocol.md](protocol.md)。

## 截图

国服终末地显式设置 `MAATOOLS_METAL=1` 后，`SCRN` 等待下一个符合条件的 drawable。
除普通的 `present`，终末地还使用 `presentAfterMinimumDuration:`，两者均保留原有调用和参数。
GPU 将单采样、允许读回的 BGRA8 纹理复制到共享缓冲区，vImage 将其转换为 RGBA。
若 hook 未安装、尺寸与 `SIZE` 不一致、读回失败或 150 ms 内没有完成，则继续使用下方截图路径。
超时覆盖等待 drawable 及 GPU 复制，不限制后续窗口截图的耗时。多个客户端同时请求时，
新请求替换仍在等待 drawable 的旧请求，旧请求可回退。独立 `MTL` 命令失败时仍返回三个零值。

默认路径中，`MaaTools.screenshot()` 把 `AKInterface.windowImage()` 拿到的 `CGImage` 画进
`width × height × 4` 的缓冲区（`width/height` 就是上报给客户端的 `SIZE`），再整体发送。

`windowImage()` 的取图顺序：

1. **UIKit**（仅 Catalyst 27.3 及以上的 `com.hypergryph.endfield`）
   - 实测 macOS 27.3 上，SCK 和 CG 都可能返回尺寸正确、只有窗口底色的图片，因此优先从游戏视图取图；
   - 尺寸稳定后按 `SIZE` 创建并复用 `UIGraphicsImageRenderer`。每帧在主线程用当前
     `UIWindow.drawHierarchy` 绘制内容，不含 macOS 标题栏。绘制不完整时继续尝试窗口截图。
2. **ScreenCaptureKit**（macOS 15.2 / Catalyst 18.2 及以上）
   - 缓存 `SCShareableContent` 5 秒，避免每帧枚举；
   - `SCContentFilter(desktopIndependentWindow:)` + `sourceRect`（窗口内容，裁掉标题栏）；
   - 输出尺寸 = 内容原生像素（`content × pointPixelScale`）。**不能让 SCK 输出更大的尺寸**：
     它不会放大内容，而是把画面钉在左上、其余留黑。
3. **CGWindowListCreateImage**：系统低于 18.2（`sckAvailable == false`）或 SCK 抛错时兜底，
   在后台线程执行。

SCK 和 CG 路径每帧重新解析窗口 id、frame 和内容区，窗口移动/重建无需额外处理。

### 尺寸与朝向

`AKInterface.screenMetrics` 决定 `SIZE` 与触控换算比例：

- 候选值取 `UIScreen.nativeBounds`，但必须**连续 1 秒稳定**；
- 朝向参考优先用 PlayCover 配置里的 `windowWidth/windowHeight`，没有配置才用稳定的窗口 frame；
- 最后用游戏自身的 `UIWindow.bounds` 兜底：横屏 UI 不可能对应竖屏 `SIZE`；
- `scale = size.width / uiBounds.width`，`TUCH` 坐标除以它即可回到 UIKit 点坐标系。

这样即使开启 `inverseScreenValues`（PlayTools 会把 `nativeBounds` 报成竖屏）也不会出现宽高翻转。

## 触控

`Toucher.touchcam` 保持 PlayTools 的语义（`.began` 分配 id、`.ended` 释放），命中测试后通过
`PTFakeMetaTouch` 注入：

- `PTFakeMetaTouch` 是注入的 PlayTools 里的 ObjC 类，PlayTools 没有发布 Swift module，因此按类名 +
  选择器解析，首次成功后缓存 IMP；
- 缺失时启动阶段会记录一条错误，之后每次触摸静默失败（不会崩溃）。

## 配置读取

插件**不往 PlayCover 的设置里写任何键**：安装 dylib 本身就是开关，其余开关全部读环境变量。

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `MAATOOLS_ENABLE` | `true` | 是否启动服务 |
| `MAATOOLS_PORT` | `1717` | 监听端口 |
| `MAATOOLS_METAL` | `false` | 是否安装 Metal hook，国服终末地同时用于 `SCRN` |
| `MAATOOLS_DEBUG` | 关闭 | 是否写调试日志 |

唯一从文件读取的是 PlayCover 自己拥有的 `windowWidth`/`windowHeight`
（`~/Library/Containers/io.playcover.PlayCover/App Settings/<bundle-id>.plist`），用于在启动时判定
窗口尺寸/朝向；缺失时退回"窗口 frame 稳定 1 秒"的判断。

## 标题栏与退出

`UIWindowScene.title` 对 PlayCover 的游戏窗口不生效。Catalyst 没有 AppKit SDK，但 AppKit 一定在进程里，
所以 `MaaAppKit.m` 只引入 Foundation、局部声明 `NSApplication`/`NSWindow`，对外暴露三个 C 函数
（读/写标题、退出）。Swift 侧直接调函数，没有类名、selector 或 KVC 查找；符号在运行时绑定
（工程设置 `-Wl,-undefined,dynamic_lookup`）。

退出不用上游的 `NSApplication.terminate:`（AppKit 桥里也不提供这个入口）：采样栈显示它会阻塞在
`-[NSApplication _shouldTerminate]` → `nextEventMatchingMask:` → `RunCurrentEventLoopInMode`，
等待一个 Catalyst（run loop 归 UIKit 管）永远不会发出的终止回复——表现为窗口消失、进程还在且无响应。
`exit()` 也会卡在运行时清理上，所以直接 `_exit()` 结束进程。

## 线程模型

| 工作 | 线程 |
| --- | --- |
| 协议解析、截图、绘制 | 主 actor（游戏主线程空闲时才执行） |
| 触摸注入 | `PlayInput.touchQueue`（独立串行队列） |
| CG 兜底抓图 | 后台线程 |
| Metal 抓取 | 游戏渲染线程 + blit 回调 |

截图在主 actor 上串行执行，因此单帧耗时直接决定客户端看到的最大帧率；实测窗口 1024×768 时
SCK 单帧 8–35 ms。
