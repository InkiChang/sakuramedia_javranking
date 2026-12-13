<h1 align="center">SakuraMedia JavRanking 影片排行榜</h1>

<p align="center">SakuraMedia 社区插件：从 JavRanking 公开榜单抓取番号，自动补齐影片资料并写入排行榜。</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT">
  <img src="https://img.shields.io/badge/version-2.0.0-green" alt="Version: 2.0.0">
  <img src="https://img.shields.io/badge/Host_API-18-orange" alt="Host API 18">
</p>

## 这是什么

一个 SakuraMedia 排行榜来源插件。它读取 [JavRanking](https://javranking.cc/zh-hans/rankings/index.md) 公开 Markdown 页面里的七个榜单番号，按上游名次顺序交给 SakuraMedia 宿主：本地已有影片直接复用，只有缺失的番号才调用已启用的元数据源补齐资料，最后写入排行榜。

- 来源：`javranking_cc`，周期固定 `all`
- 榜单：固定七个，顺序见下表
- 调度：默认每日 04:20 同步全部七榜；也可手动同步全部或单个榜单
- 月榜：每次同步从榜单目录动态发现最新已发布月份，不写死月份

## 榜单（v2 固定顺序）

| 顺序 | `board_key` | 榜单 | 上游目录条目 | 周期 |
| --- | --- | --- | --- | --- |
| 1 | `weekly_hot` | JavRanking 本周热播 | `javranking-hottest-top250-weekly` | `all` |
| 2 | `javlibrary_monthly` | JavLibrary 月度 TOP100 | `javlibrary-monthly-YYYY-MM` | `all` |
| 3 | `fanza_monthly` | FANZA 月榜 | `dmm-monthly-YYYY-MM` | `all` |
| 4 | `javdb_censored_monthly` | JavDB 有码月榜 | `javdb-censored-monthly-YYYY-MM` | `all` |
| 5 | `awarded` | 全站神作总榜 TOP100 | `most-awarded-videos` | `all` |
| 6 | `javlibrary` | JavLibrary TOP250 | `javlibrary-top250` | `all` |
| 7 | `javdb_top250` | JavDB TOP250 总榜 | `javdb-top250` | `all` |

“上游目录条目”是站点 rankings 目录里的实际条目名。FANZA 月榜的产品显示名是 FANZA，但上游条目仍是 `dmm-monthly-YYYY-MM`；插件按 `dmm-monthly` 前缀发现月份，不做显示名映射。

## 快速安装

前置条件：SakuraMedia 后端（Host API 18）；Python >= 3.10；无需额外依赖包。

方式一，插件管理页上传 Release 中的 `sakuramedia_javranking-2.0.0.zip`（不要解压），安装后重启 API 与 APS。

方式二，命令行（容器名和路径换成实际值）：

```sh
docker cp 'sakuramedia_javranking-2.0.0.zip' <容器>:/tmp/javranking.zip
docker exec <容器> python /app/cli.py plugins install /tmp/javranking.zip
```

## 快速开始

1. 安装并重启后，打开 SakuraMedia「任务管理」，手动触发 **同步 JavRanking 全部七个榜单**；或先试最小榜：

```sh
python /app/cli.py aps javranking-board --params-json '{"board_key":"weekly_hot"}'
```

月榜可把 `board_key` 换成 `javlibrary_monthly`、`fanza_monthly` 或 `javdb_censored_monthly`，具体读取哪个月份由榜单目录自动决定。

2. 等任务显示 completed（`queued` 只表示排队）。

3. 打开「榜单 → 筛选 → 来源 JavRanking」，周期选「全部」，应能看到对应榜单。

预期输出：任务结果里 `fetched_numbers` 是抓到的番号数，`stored_items` 是写入榜单数；两者可能不同，差值就是 `skipped_movies`（未能补齐资料的番号数），这不是抓取失败。字段名以实际任务结果为准。

## 调度与手动同步

- 默认调度为每日 04:20，cron 表达式 `20 4 * * *`。
- 任务 key 保持 `javranking_weekly`（同步全部七榜）和 `javranking_board`（同步指定单榜，仅手动触发）。
- 单榜重试命令同上，把 `board_key` 换成上表中任意值。
- 全部同步按上表顺序依次执行七榜；单榜失败会记录到任务错误汇总，不会清空其他榜单已写入的数据。

## 月榜如何选择月份

三个 `*_monthly` 榜单在每次同步时都会重新读取榜单目录 `https://javranking.cc/zh-hans/rankings/index.md`：

1. 从目录中匹配 `<前缀>-YYYY-MM` 形式的条目，忽略格式异常、月份非法以及晚于当前月份的条目。
2. 选择其中最新（年、月最大）的已发布月份，再读取 `https://javranking.cc/zh-hans/rankings/<条目>.md`。
3. 若目录不可达、格式变化或没有任何有效月份，本次更新失败并保留旧榜，不会猜测月份或回退到硬编码值。

因此，如果当月榜单尚未发布，插件会继续使用上一个已发布月份。v2 的 `period` 固定为 `all`，不提供按月份手动选择的界面；月份只由榜单目录决定。月榜滚动到新月份时，同一 `board_key` 的内容更新为新月份榜单，不保留历史月份榜单。

## 同步与更新语义

- 每榜每次重新读取完整名单并更新名次；插件读取上游的完整榜单顺序，不截断。
- 已存在的影片直接复用本地资料，只有本地缺少的番号才调用已启用的元数据源。
- 下榜不会删除影片。
- 榜单低于安全下限、表格格式变化、月榜目录异常或候选影片均无法解析时，不覆盖旧榜。
- 全站神作总榜继续使用插件数据目录下的 `awarded-numbers.json` 番号缓存；缓存不可写时自动退化为内存模式（当次可用、下次重解析）。

## 安装包与构建

发布包文件名由 manifest 版本决定，当前为 `dist/sakuramedia_javranking-2.0.0.zip`，同目录另有对应的 `.sha256` 校验文件。

在仓库根目录执行：

```sh
python3 build.py
```

构建脚本会从 `sakuramedia_javranking/manifest.json` 读取版本号并据此命名输出，自动收录 `sakuramedia_javranking/` 包目录下的发布文件，并把它们放在 ZIP 根目录，确保 SakuraMedia 插件安装器能直接读取 `manifest.json`；随后校验 ZIP 内容并输出 `dist/*.zip` 和 SHA-256。它拒绝覆盖已存在的压缩包或校验文件，需要重跑时先自行删除。旧版独立的打包目录已移除，请勿再使用旧路径。

## 测试

```sh
# 纯离线用例（source / build），无需宿主源码
python3 -m pytest -q tests_javranking

# Host API 用例（需要 SakuraMedia 后端源码路径）
SAKURA_BACKEND=/path/to/sakuramediabe python3 -m pytest -q tests_javranking
```

未设置 `SAKURA_BACKEND` 时，依赖宿主 contracts 的 Host API 用例会 **skip**；skip 不等于通过，发布前应设置后端路径完整跑一遍。

## 范围与未包含项

- 本次纳入并冻结上述七个榜单及其顺序。
- `javranking_top250` 尚未加入，本次不提供。
- 其他 JavDB 榜单不在本次范围。
- `UpgradeRequired` 相关处理不在本次范围。
- 不恢复已下线的 `dmm_weekly` 周榜。

## 已知限制

- 入库覆盖率取决于已启用的元数据源；未配置代理或元数据源不可达时覆盖率更低。不同榜单、不同月份的实际覆盖率会有差异，跳过数会如实记录，这不是榜单抓取失败。
- 本次发布以离线单元测试和本地代码审查为准，未对线上七个榜单逐页做人工验收；上游页面结构或目录格式变化仍可能导致首次线上同步失败并保留旧榜。
- 全站神作总榜需逐条解析 100 个公开影片详情页获取番号，首次同步较慢；后续依赖 `awarded-numbers.json` 缓存。
- 上游站点允许缺片，部分番号可能永远无法匹配到影片资料。
- 月榜发布可能晚于自然月切换，此时会继续使用上一个已发布月份。
- ARM64 未测试；开发验证仅在 Linux amd64、Host API 18 环境进行。

## 历史工具（已退役）

`tests_javranking/audit_dmm_skips.py` 是 v1 时代针对 DMM 周榜（`dmm_weekly`）的历史审计脚本，现已退役。它只适用于旧的 DMM 周榜运行日志，v2 不再包含该榜，也不在本次验收范围内；保留该文件仅为追溯历史，不应扩展其审计范围或将其结果用于 v2 验收。

## 项目结构

```text
sakuramedia_javranking/   插件源码（manifest、注册、抓取）
tests_javranking/         单元回归与历史审计工具
build.py                  仓库根目录的打包脚本（输出 dist/）
dist/                     构建产物（不入库）
```

## 适用场景

适合：想让 SakuraMedia 排行榜多一个公开榜单来源；能接受部分影片因元数据源不可达而跳过。

不适合：期望 100% 影片入库；需要下载影片或抓取图片——本插件不做这两件事。

## 贡献

欢迎 Issue 与 PR；提交前请跑通上面的回归测试，并注意未设置 `SAKURA_BACKEND` 时 Host API 用例只是 skip。

## License

[MIT](LICENSE)。榜单数据来自 [JavRanking](https://javranking.cc/zh-hans/) 公开页面，本项目不复制、不再分发站点内容，不用于商业用途。SakuraMedia 是 tinypinglite 的项目；本插件为独立社区插件，未经官方审计或背书。
