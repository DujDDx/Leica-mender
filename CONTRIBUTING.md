# Contributing / 参与贡献

Issues and pull requests are welcome in English or Chinese. 欢迎用中文或英文提交 issue 和 pull request。

**Please never upload / 请不要上传：**

- Leica firmware, or anything extracted from it: program code, disassembly listings, graphics, fonts, screenshots
  （徕卡固件，或从中提取的任何内容：程序代码、反汇编、图形、字体、屏幕截图）
- leaked or confidential documents and software（泄露的或保密的文件和软件）
- calibration chip copies, defect tables, DNGs or serial numbers of other people's cameras（别人相机的校准芯片副本、坏点表、DNG 或序列号）

**Code / 代码：**

- Dependencies only from their official source (PyPI, python.org, libusb.info), pinned and with checked hashes. No front-end build tools, nothing
  loaded from a CDN.（依赖只用官方来源，固定版本并核对哈希；前端不用构建工具，不从 CDN 加载任何东西）
- Every rule about what may be written to a camera lives in the core (`m9mender/`), never only in the user interface.
  （所有“能不能写入相机”的规则都放在核心代码里，不能只写在界面里）
- Run the tests before you send a change（提交前请运行测试）.
- Say what you have tested, and whether it was in the simulator or on a real camera.（请说明测试了什么，是在虚拟机里还是在真机上）

By contributing you agree that your contribution is licensed under the PolyForm Noncommercial License 1.0.0.
提交贡献即表示你同意按 PolyForm Noncommercial License 1.0.0 授权。
