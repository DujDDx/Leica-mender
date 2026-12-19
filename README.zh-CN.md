# Leica-mender

[English](README.md) · [免责声明](DISCLAIMER.md) · [许可证](LICENSE.md)

一个在 macOS 和 Windows 上运行的桌面软件，用来屏蔽徕卡 M9、M9-P 和 M-E（Typ 220）的亮点、暗点和坏列。这几款 CCD 相机的原厂维修软件已经找不到了。
它从你自己拍的暗场里找出新的缺陷，追加到相机自己的坏点表里，再通过 SD 卡或 USB 直接写回相机。

> **这是非官方的社区项目，与 Leica Camera AG 没有任何关联，也未获其授权或支持。**
> **禁止商业使用。** 仓库不含任何徕卡固件。

## 目前状态

**0.1.0 版，早期阶段。** 核心代码、界面（引导模式和专业模式）和两种写入流程都已完成，并配有用户手册、技术文档和开发文档。
**所有功能都只在运行原版固件的虚拟相机 [Leica-bedrock](https://github.com/DujDDx/leica-bedrock) 里测试过，没有在任何真机上写入过。**
macOS 和 Windows 上的 SD 卡处理和桌面窗口还没在这两个系统上运行过。目前还没有安装包。

在相机上使用之前，请先读[未验证的地方](docs/technical.zh-CN.md#9-未验证的地方)。

## 功能

- 同一个窗口里两种模式：给自己修相机的用户的引导模式，和给维修师傅的专业模式；中英文界面
- 从暗场（以及可选的平场）检测缺陷，合并成簇；写入前逐项检查相机校正代码的全部限制
- 严格写入：先做经过校验的完整备份；SD 卡上先写数据、最后写命令文件，强制落盘、绕过缓存读回、安全弹出；USB 只允许那一种数据类型，写完读回比对
- 只改坏点表；校准芯片上其他每个字节都会核对，保证不变
- 完全离线：不联网，没有遥测

## 运行

需要 Python 3.10 或更新版本：

```bash
python3 -m pip install -r requirements.txt
```

```bash
python3 -m m9mender
```

`python3 -m m9mender --browser` 会在浏览器里打开同样的界面（只监听 127.0.0.1）。

## 文档

- [用户手册](docs/user-guide.zh-CN.md) · [User guide](docs/user-guide.md)
- [技术文档](docs/technical.zh-CN.md)：格式、写入流程、威胁模型、未验证的地方
- [开发文档](docs/developer.zh-CN.md)：环境、测试、模拟器、修改规则
- 最初的设计文档：[docs/superpowers/specs/](docs/superpowers/specs/2026-12-18-m9-defect-mender-design.md)

支持写入的机型：M9、M9-P、M-E（Typ 220），固件 1.202、1.210 或 1.216。M Monochrom 目前只能查看。

## 许可证

[PolyForm Noncommercial 1.0.0](LICENSE.md)。禁止商业使用，例如用于收费的维修服务。转发本软件时请附上 [LICENSE.md](LICENSE.md) 和 [NOTICE](NOTICE)。
