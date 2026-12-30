# SakuraMedia JavRanking 影片排行榜

**版本：2.1.2** · **Host API：20** · **Python：>=3.10,<3.11**

JavRanking 插件将 JavRanking 站内榜单同步到 SakuraMedia 排行榜。插件先获取榜单番号，再结合本地影片库完成匹配和排行榜同步；支持内置榜单独立开关、自定义榜单、月榜周期发现、JavDB TOP250 年度榜及任务进度反馈。

## 功能概览

- 七个内置榜单可分别启用或停用。
- 自动同步提供独立总开关；也可以手动同步指定榜单。
- 支持最多 20 个自定义榜单，固定榜和动态月榜两种来源模式。
- 月榜周期从 JavRanking 目录实际发现，不根据当前日期猜测。
- JavDB TOP250 支持总榜和按年份独立保存的年度榜。
- 全站神作总榜直接解析 Markdown 榜单文件。
- 批量同步按榜单/周期报告进度；单个榜单失败不会阻断后续榜单。
- 停用或移除榜单配置不会主动删除已经保存的历史排行榜数据。

## 内置榜单

| board_key | 榜单 | 周期规则 |
| --- | --- | --- |
| `weekly_hot` | JavRanking 本周热播 | 固定为 `weekly` |
| `javlibrary_monthly` | JavLibrary 月度 TOP100 | 已发现的 `YYYY-MM` |
| `fanza_monthly` | FANZA 月榜 | 已发现的 `YYYY-MM` |
| `javdb_censored_monthly` | JavDB 有码月榜 | 已发现的 `YYYY-MM` |
| `awarded` | 全站神作总榜 TOP100 | 固定为 `all` |
| `javlibrary` | JavLibrary TOP250 | 固定为 `all` |
| `javdb_top250` | JavDB TOP250 | `all` 总榜及已启用年份 |

### 内置榜单开关

在插件设置的“内置榜单开关”中分别控制七个榜单是否参与自动同步。关闭某个榜单只会跳过后续同步，不会清除该榜单已经保存的数据。

“启用每日自动同步”是独立于榜单开关的总开关。关闭后不安排每日自动同步任务，但仍可通过任务中心手动执行指定榜单同步。

## 月榜周期

JavLibrary、FANZA 和 JavDB 有码月榜的周期以 JavRanking 目录实际公布的月份为准：

- 周期格式为 `YYYY-MM`，只注册已经发现的月份。
- 月榜周期列表不包含 `all`。
- 默认周期及自动同步选择已发现的最新月份，而不是按系统当前月份推算。
- 每个月份作为独立数据分区保存，历史月份互不覆盖。
- 手动同步内置月榜或指定年度榜时，会先刷新目录。目录请求失败时，内置月榜和已启用的年度榜可以使用缓存中已发现的周期，榜单页面仍须在线获取并通过校验。自定义月榜需要实时目录。
- 目录校验失败或没有可用月份时，相应月榜会报告错误并保留已有数据。缓存写入失败只记录警告，本轮仍使用刚发现的周期。

本周热播只使用 `weekly` 周期。

从 2.0.x 升级前，请确认宿主支持 Host API 20 和 Python 3.10。旧版单榜任务传入 `period=all` 时，本周热播会改用 `weekly`，三个内置月榜会选择最新已发现的月份。旧 `all` 分区不会自动迁移或删除。升级后请同步一次以填充新分区。

## JavDB TOP250 年度榜

JavDB TOP250 同时支持：

- `all`：总榜分区。
- 年份周期：只允许选择已经发现、且在设置中启用的年份。

年份开关由设置项 `javdb_top250_years_json` 控制，格式为 JSON 对象，键为年份、值为布尔值。例如：

```json
{
  "2023": false,
  "2024": false,
  "2025": true
}
```

新发现的年份默认不自动启用。总榜和每个年度榜分别保存，切换年份不会覆盖其他周期的数据。年份必须同时满足“已发现”和“已启用”条件才可同步。

## 自定义榜单

设置项 `custom_boards_json` 接收 JSON 数组，最多配置 20 个榜单。每项必须提供唯一的 `key`、展示名称 `name`，并且在 `slug` 与 `monthly_prefix` 中**二选一**。

### 固定榜示例

```json
[
  {
    "key": "ltx_ai_uncensored",
    "name": "LTX 模型 AI 破解精选",
    "slug": "curated-ltx-ai-uncensored",
    "period": "all",
    "min_items": 50,
    "enabled": true
  }
]
```

### 动态月榜示例

```json
[
  {
    "key": "my_monthly",
    "name": "我的自定义月榜",
    "monthly_prefix": "my-monthly",
    "period": "all",
    "min_items": 30,
    "enabled": true
  }
]
```

字段说明：

| 字段 | 说明 |
| --- | --- |
| `key` | 榜单内部标识，使用小写 snake_case，最多 40 个字符；必须唯一 |
| `name` | 榜单展示名称 |
| `slug` | 固定榜单的站内 slug；与 `monthly_prefix` 二选一 |
| `monthly_prefix` | 动态月榜前缀；插件从站内目录发现可用月份 |
| `period` | SakuraMedia 中该自定义榜单的数据分区标识，默认 `all` |
| `min_items` | 最低有效条目数量，范围 1–10000 |
| `enabled` | 是否参与同步 |

固定榜通过 `slug` 对应一个榜单；动态月榜通过 `monthly_prefix` 对应一组按月份发布的榜单，执行时按目录发现的最新月份选择来源。注意：自定义榜单的 `period` 是 SakuraMedia 的数据分区标识，不等同于上游月榜的月份。

插件仅支持 JavRanking 站内榜单，不接受任意外部 URL。来源地址由站内 slug 推导，并执行域名、路径、canonical 页面、详情标识、番号格式及重复项等校验。最低条目数保护可避免上游页面异常或内容不完整时用少量数据覆盖榜单。

停用自定义榜单或从 JSON 中移除配置，不会主动删除数据库中已经保存的历史数据。

## 同步任务

### 每日自动同步

- 任务 key：`javranking_weekly`
- 默认计划：每日 04:20（`20 4 * * *`）
- 参与范围：当前启用的内置榜单和自定义榜单。
- 是否安排自动任务由 `auto_sync_enabled` 控制。

### 手动同步单个榜单

- 任务 key：`javranking_board`
- 可指定 `board_key` 和 `period`。
- `period` 留空或填写 `auto` 时，由插件按榜单类型推导：
  - 自定义榜单：使用该项配置的 `period`。
  - 月榜：使用已发现的最新 `YYYY-MM`。
  - 本周热播：使用 `weekly`。
  - 固定榜：使用 `all`。
  - JavDB TOP250：默认使用 `all`；需要同步年度榜时，填写已启用的年份。

手动同步同样遵循榜单周期校验和自定义榜单启用配置约束。

### 批量任务进度与错误处理

批量同步会先统计启用的榜单/周期数量，再逐项执行并报告整体进度。某个榜单或周期发生异常时，会记录对应失败信息并继续处理后续项目；单项失败不会直接中止整批任务。

## 数据来源与缓存

- 内置榜单和自定义榜单来源于 JavRanking 站内页面及目录。
- 全站神作总榜从 Markdown 文件解析：
  `https://javranking.cc/zh-hans/most-awarded-videos.md`
- 神作榜解析时会校验站点链接、影片详情标识、番号格式及唯一性，并执行条目数量保护。
- 周期发现缓存：`data/javranking-periods.json`，用于保存已发现的 JavDB TOP250 年份和月榜周期。
- 历史兼容文件：`data/awarded-numbers.json`。当前版本直接从 Markdown 解析番号，不再读取或写入此文件；为兼容既有数据目录仍予以保留。

`data/javranking-periods.json` 保存已发现的年份和月榜周期；`data/awarded-numbers.json` 是历史兼容文件，当前版本不再依赖它。两者均属于运行数据，不纳入源码 ZIP。请保留现有文件，不要作为构建产物清理。

## 安装与更新

1. 从插件发布包获取与当前 SakuraMedia Host API 兼容的 ZIP 插件包。
2. 在 SakuraMedia 插件管理页面使用 ZIP 上传入口安装或更新；本插件没有额外 Python 依赖，安装或更新后重启 SakuraMedia 后端服务，使插件重新加载。
3. 在插件设置中检查内置榜单开关、自动同步开关、自定义榜单及年度榜年份配置。
4. 在任务中心查看同步任务的执行进度和结果。

请使用插件 ZIP 安装入口，不要将源码目录直接当作 ZIP 插件包上传。升级前应保留插件数据目录及其中的配置、周期缓存和神作榜缓存。

## 开发检查

插件运行环境要求：

- Python：`>=3.10,<3.11`
- SakuraMedia Host API：`20`

修改代码后可先执行基础语法检查：

```sh
python3 -m py_compile __init__.py plugin.py settings.py source.py
```

在仓库根目录运行 `python3 -m unittest discover -s tests_javranking -v` 执行离线回归测试。运行 `python3 build.py` 构建安装包，脚本会验证 ZIP 根目录结构和文件内容，并生成 SHA-256 校验文件。发布前还应在目标 SakuraMedia 环境执行官方插件检查。

## 2.1.2 版本说明

插件清单中的作者更正为 InkiChang，主页指向 [InkiChang/sakuramedia_javranking](https://github.com/InkiChang/sakuramedia_javranking)。

## 2.1.1 版本说明

- 榜单展示名称统一通过插件国际化接口翻译，补齐七个内置榜单的中英文名称。
- 手动同步周期默认使用 `auto`，按榜单类型自动选择适用周期。
- 批量同步复用同一轮已读取的目录内容，减少重复请求。
- 保持月榜按已发现月份注册、默认选择最新月份的规则。
- 保留自定义榜单、JavDB TOP250 年度榜和 Markdown 神作榜能力。

## 已知限制

- 上游站点或第三方元数据服务可能出现访问限制（例如 HTTP 403），个别影片也可能因番号缺失、详情信息异常或本地影片库未命中而无法导入。
- 月榜周期取决于上游目录实际发布情况；上游尚未发布新月份时，插件不会自行创建该月份。
- 本插件按 SakuraMedia Host API 20 和指定 Python 版本声明运行要求；不同架构及宿主环境仍应以实际部署验证为准。
