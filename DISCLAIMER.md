# Disclaimer / 免责声明

[English](#english) · [中文](#中文)

## English

**Unofficial.** Leica-mender is a private, noncommercial community project. It is not affiliated with, authorized, endorsed or supported by
Leica Camera AG. "Leica" and "M9" are trademarks or product names of their owners, used here only to say which camera the software is about.
Please do not ask Leica for support for this project.

**This software writes to your camera.** Its purpose is to change the defect table stored in your camera's calibration chip. A mistake, a
power failure or a bug at the wrong moment can erase calibration data that exists only in that one camera, and nobody may be able to restore
it. Never write anything without first making, checking and keeping the complete backup the software asks for.

**Not yet tried on a real camera.** The write procedures are based on the analysis of the original firmware and were tested in a simulated
camera ([Leica-bedrock](https://github.com/DujDDx/leica-bedrock)). A simulation is not a camera. Until there are confirmed results from real
cameras, every write is an experiment.

**No Leica software.** This repository contains no firmware, no parts of it, no graphics or fonts from it, and no keys. It contains our own code,
and facts such as addresses and data formats.

**No warranty, no liability.** The software and the documentation come as they are, without any warranty. As far as the law allows, the
contributors are not liable for any damage that comes from using them. This includes damaged cameras, lost calibration data or pictures, and
lost warranty or service claims. If you need your camera repaired, go to Leica or a qualified workshop.

**Privacy.** The software works offline and sends nothing anywhere. Copies of a camera's calibration chip contain serial numbers. Do not publish
them without thinking, and never those of other people.

**Noncommercial.** See [LICENSE.md](LICENSE.md). If this disclaimer and a license text disagree, the license text counts.

**Rights holders.** If you believe that something in this repository infringes your rights, please open an issue. We will look into it promptly.

## 中文

**非官方。** Leica-mender 是私人发起的非商业社区项目，与 Leica Camera AG 没有关联，也未获其授权、认可或支持。
“Leica”“M9”是其权利人的商标或产品名称，这里只用来说明软件针对哪款相机。请不要就本项目向徕卡寻求支持。

**本软件会写入你的相机。** 它的用途就是修改相机校准芯片里的坏点表。在错误的时刻出现失误、断电或程序缺陷，可能会抹掉只存在于这台相机里的校准数据，
而且可能没有人能恢复。写入任何内容之前，务必先按软件要求做完整备份，核对通过并妥善保存。

**尚未在真机上试过。** 写入流程依据对原版固件的分析，并在虚拟相机（[Leica-bedrock](https://github.com/DujDDx/leica-bedrock)）中测试过。
虚拟机不是真相机。在有真机的确认结果之前，每一次写入都是实验。

**不含徕卡软件。** 本仓库不包含固件或固件的任何部分，不包含其中的图形、字体，也不包含密钥。这里只有我们自己写的代码，以及地址、数据格式等事实。

**不作担保，不承担责任。** 软件和文档按现状提供，不作任何担保。在法律允许的范围内，贡献者对使用它们造成的任何损失不承担责任，
包括相机损坏、校准数据或照片丢失，以及失去保修或维修权益。相机需要维修时，请找徕卡或有资质的维修店。

**隐私。** 软件完全离线运行，不向任何地方发送数据。相机校准芯片的副本含有序列号。公开前请三思，更不要公开别人的。

**非商业。** 见 [LICENSE.md](LICENSE.md)。本声明与许可证原文不一致时，以许可证原文为准。

**权利人。** 如果你认为本仓库的内容侵犯了你的权利，请提交 issue，我们会尽快处理。
