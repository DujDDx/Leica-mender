# Leica-mender 开发文档

适用于 0.1.0 版。[English](developer.md)

怎样搭建环境、运行和测试 Leica-mender，代码怎样组织，以及怎样安全地修改。格式和流程请先看[技术文档](technical.zh-CN.md)，规则见 [CONTRIBUTING.md](../CONTRIBUTING.md)。

---

## 1. 环境

Python 3.10 或更新。在仓库文件夹里：

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

（Windows 上是 `.venv\Scripts\python`。）

| 依赖 | 用途 | 测试是否需要 |
|---|---|---|
| numpy | 检测、DNG 解码 | 需要 |
| pywebview | 桌面窗口 | 不需要 |
| pyusb + libusb | USB | 不需要（测试用假相机） |

前端没有工具链。界面是 `ui/` 下的普通 HTML、CSS 和 ES 模块，改完刷新即可。

依赖规则：只从官方来源获取（PyPI、python.org、libusb.info），在 `requirements.txt` 里固定版本。不要加前端构建工具，不要从 CDN 加载任何东西。

---

## 2. 运行

| 命令 | 作用 |
|---|---|
| `python3 -m m9mender` | 桌面窗口（pywebview） |
| `python3 -m m9mender --browser` | 在默认浏览器里打开同样的界面，服务只监听 127.0.0.1 |
| `--port N` | `--browser` 使用固定端口（默认自动选一个空闲端口） |
| `--no-open` | 配合 `--browser`：只打印地址 |
| `--fake-card DIR` | 把一个文件夹当作 SD 卡（可重复）；这时不列真实的卡 |
| `--debug` | 窗口里打开网页检查器 |

开发服务器只绑定 127.0.0.1，打印的地址里带一个随机口令（`#token=…`）。每个接口调用都必须在 `X-Token` 里带上它；还会检查 Host 头；只接受接口名单里的名字；并发送严格的 Content-Security-Policy。

### 没有相机时

```bash
M9MENDER_HOME=/tmp/m9home python3 -m m9mender --browser --fake-card /tmp/card
```

- `M9MENDER_HOME` 让测试用的工作区和真实的分开。
- `--fake-card` 给界面一张"卡"，其实是一个文件夹。在界面里准备备份卡，然后自己扮演相机：把一个芯片镜像以 `EEPROM.BIN` 放进文件夹，再在界面里读取。
- 测试用的芯片镜像：`tests/fixtures.py` 能生成合成的（`chip_image()`）；有 Leica-bedrock 时，`bedrock.firmware.sample_chip(bedrock.firmware.load())` 给出固件自带的模板芯片。这些文件不要放进仓库（`*.bin` 已被忽略）。
- 合成 DNG：`tests/simsensor.py` 里的 `write_dng()` 能写出带人工缺陷的 DNG。

想完整扮演相机，可以把这个卡文件夹交给模拟器执行（第 4 节）：原版固件会照着软件写的内容去做。

---

## 3. 测试

```bash
python3 -W error::ResourceWarning -m unittest discover -s tests
```

| 文件 | 内容 |
|---|---|
| `test_blemish.py` | 坏点表的解析、生成、校验，全部固件限制，簇合并 |
| `test_detect.py` | 用合成 DNG 测检测 |
| `test_core.py` | 芯片解析和检查、外科式重建、写入包检查、针对那个 HTML 工具各个错误的反例 |
| `test_sdcard.py` | 用文件夹卡测 SD 流程：每一步失败、读回不一致、系统附带文件、读回卡 |
| `test_api.py` | 通过接口走完整个引导流程，SD 和 USB（假 PTP 相机）各一遍；原厂记录锁定；白名单；只有接口函数是公开的 |
| `test_simulator.py` | 在 Leica-bedrock 里端到端运行（第 4 节） |

`tests/fixtures.py` 生成合成的芯片和坏点表；`tests/simsensor.py` 是检测测试用的传感器校正模型。

全部测试大约 75 秒，大部分时间花在模拟器测试上。

---

## 4. 模拟器测试

`tests/test_simulator.py` 把本软件生成的卡和 USB 命令交给 Leica-bedrock 的模拟相机，用原版固件 1.216 执行：

- 用卡备份；用卡写入；验证备份；用卡回滚，每次都检查固件载入内存的坏点表；
- USB 写入、读回、重启、再读回；
- 各种拒绝（确认码错误、未知的 CCDDATA、被拒绝的 PTP 类型），检查芯片完全没有被动过。

需要 Leica-bedrock 仓库、它的工具链和固件文件，按那个仓库的说明准备。测试在本仓库旁边找 Leica-bedrock，或者用 `LEICA_BEDROCK` 指定位置：

```bash
LEICA_BEDROCK=/path/to/Leica-bedrock python3 -m unittest tests.test_simulator
```

缺少这些时，测试会跳过，不算失败。模拟不等于真机：闪存芯片是替身（技术文档第 9 节）。

---

## 5. 目录结构

```
m9mender/
  core/            格式和规则，除读 DNG 外没有 I/O
    pwad.py        PWAD 归档；外科式 replace()
    chip.py        256 KB 芯片：检查、身份、替换 BLEMISH、CRC
    blemish.py     坏点表：解析、校验、生成、由缺陷生成记录
    detect.py      缺陷检测
    dng.py         DNG 原始数据读取
    package.py     基线检查、写入包及其核对
  write/
    sdcard.py      严格 SD 流程（prepare、inspect、collect）
    ptp.py         带白名单的 PTP 会话；libusb 传输
    usb.py         USB 写前检查、写入、验证
    volumes/       SD 卡后端：base、folder（测试和 --fake-card）、macos、windows、linux
  workspace.py     每台相机一个文件夹；步骤；写入包；日志
  audit.py         只追加的 JSON 行日志
  errors.py        错误代码和英文文字；MenderError
  api.py           给界面用的接口
  server.py        开发服务器（127.0.0.1，口令）
  app.py           pywebview 窗口
ui/
  index.html、css/app.css
  js/app.js        状态、渲染、设置、免责声明
  js/api.js        桥接：pywebview 或开发服务器
  js/guided.js     七个步骤
  js/expert.js     六个标签页
  js/sensor.js     传感器图（canvas）和像素放大图
  js/widgets.js    选卡、选文件、输入确认、问题列表
  js/dom.js、js/i18n.js
  i18n/zh.js、i18n/en.js
tests/
docs/
```

---

## 6. 修改代码的规则

1. **所有"能不能写入"的规则都放在核心里**，不能只放在界面里。界面只显示核心的判断。
2. **只改 BLEMISH。** 任何会改动其他条目、CCDDATA 里其他成员或目录的改动，都必须让写入包核对失败。
3. **USB 只写类型 5/7。** 不要放宽 `ptp.Session` 的白名单。想为诊断读其他类型，先弄清固件怎样处理它们。
4. **命令文件内容固定。** 用户输入的东西不能进入命令文件。
5. **绝不留下没读回核对过的命令文件。** `sdcard.prepare` 里新加的每一步，都必须放在失败时删除 `M9DBGCMD.INI` 的那个 `try` 里面。
6. **每种失败都是带代码的 `MenderError`。** 在 `errors.py` 里加代码和英文文字，在 `ui/i18n/zh.js` 的 `err` 里加中文。
7. **不联网**，没有遥测，不从 CDN 加载。
8. **仓库里不放固件**，不放任何从固件提取的内容，不放别人的芯片副本、DNG 或序列号。

### 加一条坏点表检查

1. 在 `core/blemish.validate()` 里追加 `problem('table.<名字>', …)`（阻止生成的问题），或者加在 `warnings()` 里（只提示）。
2. 在 `errors.py` 的 `MESSAGES` 里加 `'table.<名字>'` 和英文模板。
3. 在 `ui/i18n/zh.js` 的 `err` 里加中文。
4. 在 `tests/test_blemish.py` 里加一个触发它的测试，和一个刚好在限制以内的测试。

界面不用改就会显示新的问题。

### 加一个接口

1. 在 `api.Api` 上加方法，标 `@endpoint()`；会修改状态的标 `@endpoint(mutating=True)`。返回字典；出错时抛出 `MenderError`。
2. `Api` 上其他所有东西都保持私有（以 `_` 开头）：只有接口函数可以公开。`test_only_endpoints_are_public` 会检查这一点，因为 pywebview 会把公开属性交给页面。
3. 界面里用 `act('name', [参数], 忙碌提示)` 调用（`ui/js/app.js`）。

### 加界面文字

在 `ui/i18n/zh.js` 和 `ui/i18n/en.js` 里都加上这个键。（错误文字例外：英文来自 `errors.py`，所以只有 `zh.js` 有 `err`。）检查两边的键是否一致：

```bash
node -e "Promise.all(['zh','en'].map(l=>import('./ui/i18n/'+l+'.js'))).then(([z,e])=>{const k=o=>Object.keys(o.default).filter(x=>x!=='err').sort().join();console.log(k(z)===k(e)?'same keys':'keys differ')})"
```

---

## 7. SD 卡后端

后端（`write/volumes/base.Backend`）负责列出卷，并提供 SD 流程用到的基本操作：`sync_file`、`sync_dir`、`read_uncached`、`remount`、`eject`、`set_label`、`prepare_volume`（防索引标记）和 `junk`（我们文件旁边的系统文件）。`remount_required` 表示读回前是否需要先卸载再挂载。

`FolderBackend` 就是一个文件夹；它记录每一次调用，并且能在指定的步骤失败（`fail_at`），测试用它来确认任何情况下都不会留下没核对过的命令文件。

macOS 和 Windows 后端还没在这两个系统上运行过。测试时请用为模拟器准备的卡，不要用相机，并检查：

- 只列出可移动卷，文件系统、容量、分区数正确；
- `prepare` 之后，卡上的文件（换一台机器读）和应写的内容完全一致；
- 在每一步拔卡，留下的状态和技术文档 6.4 节列的一致；
- 弹出后卡确实被释放。

---

## 8. 还没做的

- 安装包、代码签名、macOS 公证（计划用 PyInstaller，并配带哈希锁定的依赖文件）。
- 在 macOS 和 Windows 上实际运行后端和 pywebview 窗口。
- 支持 M Monochrom（要先分析它的固件）。
