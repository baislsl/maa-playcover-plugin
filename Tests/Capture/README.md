# 复测终末地截图

环境包括 macOS 27.3、Xcode、Python 3 和 NumPy。测试只读本机游戏窗口。进程外 SCK 对照需要运行测试的宿主已有录屏授权，脚本不会申请权限。不具备该授权时可用 `--modes UKIT METL SCK_ CGL_` 排除进程外对照。

## 构建

从仓库根目录运行。将测试插件放在单独目录，避免覆盖日常使用的 dylib。

```sh
mkdir -p build/capture-test
cp -R Sources MaaPlugin.xcodeproj build.sh build/capture-test/
(cd build/capture-test && patch -p1 < ../../Tests/Capture/strict.patch && ./build.sh)
swiftc -O -parse-as-library Tests/Capture/ExternalSCK.swift -o build/external-sck
swiftc Sources/MaaPlugin/Core/MetalCapture.swift Tests/Capture/RequestTests.swift -o build/request-tests
build/request-tests
```

单独启动国服终末地，沿用平时的启动参数，将插件路径换成 `build/capture-test/build/MaaPlugin.dylib` 的绝对路径，并加上 `--env MAATOOLS_METAL=1`。只加载这一份 MaaPlugin。关闭调试日志及实时预览，保持 1280×720，在游戏内选择固定场景。测试结束后退出游戏，下一次使用日常启动参数。

## 测量

```sh
pid=$(lsof -nP -t -iTCP:1717 -sTCP:LISTEN)
python3 Tests/Capture/benchmark.py "$pid" --out build/burst.csv
python3 Tests/Capture/benchmark.py "$pid" --modes IDLE UKIT METL EXTS --rounds 2 --frames 50 --hz 10 --out build/paced.csv
python3 -B Tests/Capture/compare.py > build/pairs.csv
python3 Tests/Capture/summary.py build/burst.csv build/paced.csv
```

- `strict.patch` 只给测试副本增加四个单独取图的命令。各自失败时返回空帧，不会自动切换后端。正式插件不含这些命令。
- `UKIT`、`METL`、`SCK_` 和 `CGL_` 分别代表 UIKit、Metal、进程内 ScreenCaptureKit 和 CG。正式 `SCRN` 支持自动回退，可用 `--modes SCRN` 单独测整条链路。
- `EXTS` 是独立 Swift 进程，复用 SCK 窗口过滤器并将图片缩放到相同大小，经单独的回环 TCP 连接返回。辅助进程与游戏内服务器的实现不同。
- 每轮每个后端预热 5 帧，偶数轮反向执行。单连接串行请求。延迟包含请求发送至收完图片的时间。吞吐另含客户端网格采样和统计时间。
- 对 32×18 网格取样，RGB 三个通道的空间标准差最大值大于 10 记为非空白，任意采样点变化记为更新。静止画面可重复，暗场或纯色画面可能被误判。请对照实际 UI。
- `compare.py` 连续取 UIKit、Metal、UIKit 三帧，统计全图 RGB 平均绝对误差、交换红蓝或上下翻转后的误差，及各通道误差都不超过 8 的像素比例。
- CPU 采自 `ps` 进程累计 CPU 时间的差值，按采样时长折算，100% 为一个逻辑核。每个区块的时长和 CPU 值在逐帧 CSV 中重复，汇总时只取每个区块的第一行。`IDLE` 不发截图请求。
