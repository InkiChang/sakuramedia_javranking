# SakuraMedia JavRanking 影片排行榜

**版本 2.1.1** · **Host API 20** · **Python >=3.10,<3.11** · **MIT License**

这是 SakuraMedia 的 JavRanking 排行榜来源插件。本仓库是 [InkiChang/sakuramedia_javranking](https://github.com/InkiChang/sakuramedia_javranking) 的 Fork，由 Tonyzsz 维护改进，并计划将通用改进提交回上游。

## 2.1.1 功能

- 七个内置榜单独立启用/停用，并支持自动同步总开关。
- 最多 20 个自定义榜单，支持固定 slug 和动态月榜前缀。
- 月榜周期从 JavRanking 目录发现，只注册已发现的 `YYYY-MM`，自动选择最新已发布月份。
- JavDB TOP250 支持总榜及按年份独立启用的年度榜。
- 神作总榜直接解析 JavRanking Markdown 文件。
- 批量同步复用一轮目录读取，报告整体进度，并隔离单榜失败。
- 自定义来源执行站点、路径、canonical、番号格式、重复项和最小条目数校验。

详细功能、配置字段和安装说明见 [插件 README](sakuramedia_javranking/README.md)。

## 项目结构

```text
sakuramedia_javranking/   可直接安装的插件源码
tests_javranking/         离线单元测试与历史审计工具
build.py                  ZIP 构建及完整性校验
LICENSE                   MIT License
```

## 开发与验证

要求 Python 3.10；插件运行依赖由 SakuraMedia Host API 提供。

```sh
python3 -m py_compile sakuramedia_javranking/*.py
python3 -m unittest discover -s tests_javranking -v
python3 build.py /tmp/sakuramedia_javranking-2.1.1.zip
```

构建产物 ZIP 的根目录直接包含 `manifest.json`、`__init__.py` 和插件模块；构建脚本会生成 SHA-256 校验文件。测试、运行缓存和临时文件不会进入安装包。

## 发布说明

- 插件版本：`2.1.1`
- SakuraMedia Host API：`20`
- Python：`>=3.10,<3.11`
- 插件市场 Release API：`https://tinypinglite.github.io/sakuramedia-plugin-market/releases/sakuramedia_javranking.json`

正式发布前，需完成本仓库的离线测试、SakuraMedia 官方插件检查及 ZIP 安装包验证。发布后再向原作者仓库提交 Pull Request。

## License

MIT，见 [LICENSE](LICENSE)。上游项目及原作者版权信息予以保留。
