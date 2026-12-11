# 项目特殊操作与技能

> 创建时间：2026-12-10 10:55:50 +0800
> 最近更新：2026-12-10 21:35:46 +0800

## 1. 文档用途

记录项目中不常见但需要反复使用的特殊操作。

例如：
- Docker 特殊权限处理、目录挂载。
- 特殊环境启动方式。
- 数据迁移和文件传输。
- 特殊部署、调试和权限配置。
- 容易遗忘的项目专属命令。

## 2. 记录要求

- 记录具体场景和操作命令。
- 写清楚执行前提和注意事项。
- 尽量提供可以直接复制的命令。
- 只记录经过验证的操作。
- 不记录密码、Token 等敏感信息。
- 有变更时更新更新时间和变更记录。

## 3. 特殊操作记录

### 在 main 上开发和发布

使用一个 GitHub 仓库，日常开发和发布都在 `main`。源码、测试、构建文件、`prompt.md` 和 `vibecoding/` 一起提交。版本通过 Git 标签标记。账号数据库、日志图片、已下载的离线地图包和密钥保存在运行机器上。

以下命令用于首次推送，假定 Git 已配置署名和邮箱，并已在 GitHub 创建空的 `WanderMark` 仓库。将 `YOUR_GITHUB_USERNAME` 换成仓库所有者的用户名。

```bash
cd ~/workspace/WanderMark
git init -b main
git add .
git diff --cached --name-only
git commit -m "Release WanderMark v0.1.0"
git remote add origin https://github.com/YOUR_GITHUB_USERNAME/WanderMark.git
git push -u origin main
git tag -a v0.1.0 -m "WanderMark v0.1.0"
git push origin v0.1.0
```

已有本地仓库或 `origin` 时，沿用现有仓库，先用 `git status` 和 `git remote -v` 检查分支及远端。推送标签后，在 GitHub Releases 页面选择对应标签发布。下一次发布使用新的版本号。Docker 构建和启动见 [README](../readme.md#5-使用方法)。

交给 Agent 时，可以直接说「先读根目录的 `prompt.md` 和 `vibecoding/project_handover.md` 最新一条。本轮任务是……」

## 4. 变更记录

| 时间 | 修改内容 |
|---|---|
| 2026-12-10 10:55:50 +0800 | 初始化文档 |
| 2026-12-10 20:10:46 +0800 | 补充私有开发、公开版本导出和 Agent 接手流程。 |
| 2026-12-10 20:15:32 +0800 | 调整为单一私有仓库，按文件从 develop 发布到 main。 |
| 2026-12-10 21:35:46 +0800 | 改为只维护 main，源码与交接资料一起提交。 |
