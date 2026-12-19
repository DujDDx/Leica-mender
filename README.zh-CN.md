# Leica-mender

[English](README.md) · [免责声明](DISCLAIMER.md) · [许可证](LICENSE.md)

一个在 macOS 和 Windows 上运行的桌面软件，用来屏蔽徕卡 M9、M9-P 和 M-E（Typ 220）的亮点、暗点和坏列。这几款 CCD 相机的原厂维修软件已经找不到了。
它从你自己拍的暗场里找出新的缺陷，追加到相机自己的坏点表里，再通过 SD 卡或 USB 直接写回相机。

> **这是非官方的社区项目，与 Leica Camera AG 没有任何关联，也未获其授权或支持。**
> **禁止商业使用。** 仓库不含任何徕卡固件。

## 目前状态

**设计阶段，还没有可用的软件。** 设计文档见
[docs/superpowers/specs/2026-12-18-m9-defect-mender-design.md](docs/superpowers/specs/2026-12-18-m9-defect-mender-design.md)。

设计依据的事实来自对原版固件的分析，以及在虚拟相机 [Leica-bedrock](https://github.com/DujDDx/leica-bedrock) 中的测试。
**所有写入流程都还没有在真机上试过。**

## 计划功能

- 同一个窗口里两种模式：给自己修相机的用户的引导模式，和给维修师傅的专业模式
- 从暗场（以及可选的平场）检测缺陷，合并成簇；写入前逐项检查相机校正代码的全部限制
- 严格写入：先做经过校验的完整备份；SD 卡上先写数据、最后写命令文件，强制落盘、绕过缓存读回、安全弹出；USB 只允许那一种数据类型，写完读回比对
- 中英文的完整用户手册、技术文档和开发文档

## 许可证

[PolyForm Noncommercial 1.0.0](LICENSE.md)。禁止商业使用，例如用于收费的维修服务。转发本软件时请附上 [LICENSE.md](LICENSE.md) 和 [NOTICE](NOTICE)。
