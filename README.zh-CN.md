# SchDoc Toolkit

[English](README.md) · GPL-3.0-only · Python 3.12 · Altium 集成功能需要 Windows

面向 Altium Designer 原理图的证据驱动工具集：

- **读取**：不启动 Altium，读取 `.PrjPcb`／`.SchDoc` 的器件、引脚、网络与连接证据。
- **审核**：输出 BOM、图纸注释、悬空引脚、疑似断头线和绘图问题。
- **连接契约**：按明确的设计意图逐引脚校验，并检查快照完整性和源文件时效。
- **仿真**：运行独立编写的 ngspice deck，要求有限测量值和数值断言。
- **渲染复核**：把已保存的 `.SchDoc` 渲染成 PNG。
- **绘制与修改**：通过 Altium 脚本读取真实引脚端点、摆放器件、接线和修改文字；修改必须显式确认，编辑前必须备份，请求必须关联，修改超时后绝不自动重试。

可复用的 Agent Skills 位于 [`skills/`](skills/)。仓库只含源码和合成示例，不包含客户原理图、受控元件库、厂家手册、阅读器 EXE 或仿真器二进制。

## 证据边界

| 输出 | 能证明什么 | 不能证明什么 |
|---|---|---|
| 阅读器快照／报告 | 解析出的结构及经验证的连接证据 | 电路用途、额定值或安全性 |
| 连接契约 | 契约列出的引脚、网络身份、参数和源文件时效 | 未列出的连接、Altium 原生编译／ERC |
| 绘图检查／渲染 | 已保存文件的几何与可读性问题 | 电气连接正确性或电路设计合理性 |
| ngspice 结果 | 给定 deck、模型、激励和断言的结果 | 实际硬件性能、厂家模型保真度或生产放行 |
| Altium 修改响应 | Altium 报告的操作及备份／哈希记录 | 未经保存后回读的设计结论 |

工具不会从原理图猜测 SPICE 网表。仿真进程退出码为 0 不等于通过，必须配置数值断言。

## 安装

使用 64 位 Python 3.12：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install .
```

安装过程会从外部来源获取 `altium-monkey`、`olefile` 和 Pillow。请阅读 [NOTICE](NOTICE)，特别注意 altium-monkey 的 AGPL 条款。只进行解析、契约校验或仿真时，不需要安装 Altium。

另行安装 [ngspice](https://ngspice.sourceforge.io/)，然后加入 `PATH`、设置 `NGSPICE_BIN`，或通过 `--ngspice <可执行文件路径>` 指定。

## 独立示例

在仓库根目录执行：

```powershell
schdoc-toolkit validate examples\synthetic\connection-contract.json

schdoc-toolkit simulate examples\simulation\rc.cir `
  --assertions examples\simulation\assertions.json `
  --out review-output\rc --ngspice C:\path\to\ngspice_con.exe
```

连接契约示例是为测试校验器而虚构的数据，不是解析器输出，也不是真实电路。RC 示例检查理想 1 kΩ／1 µF 网络在一个和五个时间常数处的响应，其数值上下限只用于演示软件断言。

## 审核真实项目

输出目录应放在源工程之外：

```powershell
ad-schematic-reader inspect C:\work\board.PrjPcb --pretty
ad-schematic-reader snapshot C:\work\board.PrjPcb --out C:\review\board-snapshot --pretty
ad-schematic-reader verify C:\review\board-snapshot --pretty
ad-schematic-reader summary C:\review\board-snapshot --pretty
ad-schematic-reader report C:\review\board-snapshot --pretty

schdoc-toolkit check C:\work\board.PrjPcb --out C:\review\drafting.json
schdoc-toolkit render C:\work\sheet.SchDoc --out C:\review\sheet.png
```

用 `components`、`nets`、`component`、`net` 和 `connection` 做窄范围查询。`partial`、`unknown`、`not_in_source`、过期快照和不完整注释都不能作为已确认证据。完整协议见[阅读器 Skill](skills/ad-schematic-reader/SKILL.md)及其参考文档。

### 连接契约

契约必须来自经过复核的设计意图，不能由工具臆测。完整样例见 [`examples/synthetic/connection-contract.json`](examples/synthetic/connection-contract.json)。契约通过 `snapshots` 为每份快照命名，路径相对契约文件解析；也可用 `--snapshot 名称=目录` 覆盖。

每条 `connections` 需要网络名和至少两个 `sheet / designator / pin` 引用。`expected_values` 校验器件值；`fail_on_unconnected` 与 `allowed_unconnected` 控制非连接状态门禁。

同一图纸上，即使网络显示名相同，阅读器的 `net_id` 也必须一致才可通过。跨图纸语义仍需 Altium 原生编译和工程复核。默认会检查源文件哈希是否过期；`--no-verify-source` 仅用于明确的离线分析，不会跳过快照完整性检查。

## 使用 Altium 绘制与修改

前提：

1. Windows、兼容的 Altium Designer 和 DelphiScript 支持。
2. 自己拥有且已复核的 `.SchLib` 符号；此路径不支持直接用 `.IntLib` 摆放。
3. 在一次性副本上工作，保存图纸并关闭 Altium 对话框。
4. 每次修改都明确授权；`build` 和 `edit` 没有 `--apply` 会拒绝执行。

用 `--altium C:\path\to\X2.EXE` 或 `ALTIUM_EXE` 指定程序，否则会查询注册表和常见安装目录。交换目录由 `SCHDOC_EXCHANGE_DIR` 或 `--exchange` 设置，默认是公共 `altium_mcp` 目录；同一目录的命令共享 `bridge.lock`。

```powershell
# 从 Altium 读取真实电气引脚端点。
schdoc-toolkit pins C:\work\copy.SchDoc --designator U1

# 先按自己的库修改模板，再创建新图纸。
schdoc-toolkit build examples\altium\build-parts.example.json --apply

# 修改副本。--save 可选；无论是否保存都必须先备份磁盘文件。
schdoc-toolkit edit examples\altium\edit.example.json `
  --apply --backup-dir C:\review\backups --save
```

`build` 返回实测 `pin_map`，不能用器件原点猜测引脚端点。`edit` 在发送修改前，通过 Altium 实时引脚数据解析 `R1.2`、`U1.VCC` 和 `U1A.3` 等引用。详见[Altium 修改指南](docs/altium-editing.md)和[绘图约定](docs/schematic-conventions.md)。

保存后必须重新执行 `snapshot → verify → validate → check → render`。修改命令超时意味着**结果未知**，应先检查 Altium 和文件，而不是直接重跑；工具不会自动重试。备份只包含磁盘上最后保存的状态，不能代替对 Altium 未保存修改的人工保护。

## 开发与测试

```powershell
python -m pip install -e .
python -m unittest discover -s tests -t . -v
python tools/check_release.py
```

测试使用合成快照、复合文件测试向量和模拟 Altium 进程。真实 Altium 交互仍需在 Windows 上单独做集成验证。真实 ngspice 可执行前述 RC 示例。

## 贡献、安全与许可证

请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 和 [SECURITY.md](SECURITY.md)。不要提交生产原理图、客户元件库、本地交换响应、令牌、厂家手册或二进制依赖包。新增电气结论需要独立证据，新增修改操作需要失败路径与回读测试。

仓库整体采用 **GPL-3.0-only**。增强阅读器源自 [Tansuo2021/ADtoKeil](https://github.com/Tansuo2021/ADtoKeil)，源文档标注增强版作者为 `Chsier`。部分原理图模块及 DelphiScript 来自 [coffeenmusic/altium-mcp](https://github.com/coffeenmusic/altium-mcp)，原作者 Siddharth Ahuja，按 MIT 保留其许可证。修改范围和外部依赖义务见 [NOTICE](NOTICE)。

本项目是独立集成，不是 Altium 官方产品，也不是电气安全认证工具。
