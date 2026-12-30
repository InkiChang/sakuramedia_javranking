<h1 align="center">SakuraMedia JavRanking 影片排行榜</h1>

<p align="center">这里是 InkiChang 的 SakuraMedia JavRanking 插件主仓库。插件将 JavRanking 公开榜单同步到 SakuraMedia，支持手动更新、每日自动同步和按月份查看历史榜单。</p>

<p align="center">
  <a href="https://github.com/InkiChang/sakuramedia_javranking/releases/tag/v2.1.1"><img src="https://img.shields.io/badge/version-2.1.1-blue" alt="版本 2.1.1"></a>
  <a href="sakuramedia_javranking/manifest.json"><img src="https://img.shields.io/badge/Host_API-20-orange" alt="Host API 20"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT 许可证"></a>
</p>

## 安装与首次同步

1. 确认 SakuraMedia 宿主支持 **Host API 20**，后端使用 **Python 3.10**（`>=3.10,<3.11`）。
2. 在 [v2.1.1 发布页](https://github.com/InkiChang/sakuramedia_javranking/releases/tag/v2.1.1) 下载 `sakuramedia_javranking-2.1.1.zip`。同页提供 `.zip.sha256` 校验文件。
3. 在 SakuraMedia 插件安装入口上传 ZIP，重启后端服务，然后在插件设置中确认要同步的榜单。
4. 在任务中心运行单榜任务 `javranking_board`，将 `board_key` 设为 `weekly_hot`，`period` 保持 `auto`。任务完成后，在 JavRanking 来源下查看本周热播榜。

从 2.0.x 升级时，旧单榜任务的 `period=all` 仍可使用。本周热播会写入 `weekly`，三个内置月榜会写入最新已发现的月份。插件保留原 `all` 分区，不自动迁移旧记录。升级后可运行 `javranking_weekly` 填充新分区。

## 榜单与周期

七个内置榜单可以分别启用或停用。单榜任务使用 `auto` 时，插件按下表选择周期。

| 榜单 | `board_key` | 默认周期 |
| --- | --- | --- |
| JavRanking 本周热播 | `weekly_hot` | `weekly` |
| JavLibrary 月度 TOP100 | `javlibrary_monthly` | 最新已发布月份 |
| FANZA 月榜 | `fanza_monthly` | 最新已发布月份 |
| JavDB 有码月榜 | `javdb_censored_monthly` | 最新已发布月份 |
| 全站神作总榜 TOP100 | `awarded` | `all` |
| JavLibrary TOP250 | `javlibrary` | `all` |
| JavDB TOP250 总榜 | `javdb_top250` | `all` |

- **内置月榜**按 `YYYY-MM` 分区保存。手动同步历史月份时，填写目录中已发现的月份。目录请求失败时，插件可使用缓存中的周期，榜单页面仍需在线读取。
- **JavDB TOP250 年度榜**默认关闭。在 `javdb_top250_years_json` 中启用已发现的年份后，可将年份作为 `period` 单独同步。
- **自定义榜单**在 `custom_boards_json` 中配置，最多 20 个。固定榜填写 `slug`，动态月榜填写 `monthly_prefix`。动态月榜需要实时目录，按最新月份抓取，写入配置指定的分区。

默认配置还启用了 LTX 模型 AI 破解精选自定义榜。配置示例、条目数下限和缓存位置见[插件使用说明](sakuramedia_javranking/README.md)。

## 自动同步与失败处理

`javranking_weekly` 默认每天 04:20 同步已启用的榜单。关闭 `auto_sync_enabled` 后，仍可手动触发任务。

批量任务会复用本轮读取的目录，按榜单和周期报告进度。单项失败后，任务继续处理其余项目，最后汇总错误。已完成的同步结果会保留。上游返回的有效番号少于该榜单的最低要求时，插件会跳过本次写入。

## 开发与构建

在仓库根目录使用 Python 3.10 虚拟环境运行以下命令。离线测试需要 Pydantic 2，具体环境见 [GitHub Actions 工作流](.github/workflows/tests.yml)。

```sh
python -m pip install "pydantic>=2,<3"
python -m compileall -q sakuramedia_javranking
python -m unittest discover -s tests_javranking -v
python build.py
```

[构建脚本](build.py) 从插件清单读取版本，生成 `dist/sakuramedia_javranking-2.1.1.zip` 和对应的 `.zip.sha256` 文件。脚本校验 ZIP 内容，确保根目录包含 `manifest.json`，排除运行数据目录 `data/`。如果同名压缩包或校验文件已存在，脚本会拒绝覆盖。

离线测试使用模拟宿主验证任务逻辑。实际安装和在线同步仍需在 SakuraMedia 环境中验证。

## 致谢

感谢 [Tonyzsz](https://github.com/Tonyzsz) 提交 [PR #1](https://github.com/InkiChang/sakuramedia_javranking/pull/1)。该 PR 已合并到 `main` 并随 v2.1.1 发布，带来了自定义榜单、月榜周期发现、JavDB 年度榜、神作总榜 Markdown 解析，以及测试和构建改进。

## 许可

本项目采用 [MIT 许可证](LICENSE)。Copyright (c) 2026 InkiChang。
