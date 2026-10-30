# 喵伴最终工程（0.9.36 源码）

当前目录保留可继续开发的完整源码与资源：

| 目录 | 内容 |
| --- | --- |
| `miaoban_app/` | Flutter Android 应用源码、测试和已打包的 3D 资源 |
| `backend/` | AI 服务源码、测试、部署配置示例及本机数据 |
| `verdure-emo-studio/` | Verdure 3D 形象编辑器源码、模型与前端依赖 |
| `vendor/`、`models/` | 第三方 3D 模型和本地模型资源 |
| `emotes/`、`emotes_transparent/` | 原始及透明表情素材 |
| `deployment/`、`scripts/`、`docs/` | 部署脚本、工具和当前工程文档 |
| `dist/` | 最新 Android 调试安装包及其 SHA-256 校验文件 |

当前交付安装包：`dist/miaoban-0.9.36-travel-fix-debug-arm64.apk`，版本 `0.9.36 (67)`。旅行入口采用应用主题配色，修正预算框间距和错误时的空状态。公网后端已备份并部署，杭州一天完整规划与公网结果读取通过，已通过 USB 安装到手机。验证记录见 `docs/travel-validation/deployment-20261023.md`。

2026-10-21 将旧安装包、迭代文档、历史备份、早期硬件资料和可再生构建缓存移到了 `E:\毕设设计_历史归档_20261021`。归档仍在本机，未永久删除。重新构建 Flutter 应用前，需要在 `miaoban_app/` 执行 `flutter pub get`，然后按需重新构建；`.dart_tool/` 和 `build/` 会自动生成。

`backend/.env` 包含本机服务配置，不要上传或打进 APK。`backend/storage/` 及 `storage/` 可能包含用户数据，应单独备份。后端使用方式见 [backend/README.md](backend/README.md)，当前 Agent 架构见 [docs/miaoharness.md](docs/miaoharness.md)，旅行模块及手动验收见 [docs/MIAOTRAVEL.md](docs/MIAOTRAVEL.md)。

## GitHub 源码镜像

私有仓库仅保存项目自身源码、配置模板与必要文档。模型权重、用户素材、演示视频、第三方仓库、构建产物和本机密钥不纳入 Git；克隆仓库后需按各模块说明自行准备这些本地资源。LiveTalking 上游代码见 <https://github.com/lipku/livetalking>。
