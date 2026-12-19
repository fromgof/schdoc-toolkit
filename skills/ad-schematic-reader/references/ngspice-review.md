# ngspice 工况仿真审核

把 ngspice 作为静态连接审查之后的可选验证步骤。只有提供了独立编写并人工确认的 SPICE deck、器件模型、引脚顺序、激励和分析指令时才运行；不要把 Altium 快照或同名网络直接当作 SPICE 网表。

## 1. 运行前核对

- 对照原理图快照核查 deck 中的器件位号、节点和连接，记录任何有意简化的部分。
- 从器件数据手册确认模型来源、模型引脚顺序、温度参数和适用工作区；不要猜测 MOSFET、驱动器或磁件模型。
- 明确输入源、负载、初始条件、工作点／瞬态／交流分析范围，以及需要判断的测量量和允许范围。
- 为每个工况使用独立输出目录。固定报告文件会被同名新结果替换。
- 只运行可信 deck；SPICE 控制命令和写文件指令可能按其自身语义创建其他文件。

## 2. 调用 Runtime

省略 `--ngspice` 时从 `PATH` 查找；也可以用 `--ngspice <path>` 指定已安装的 Windows ngspice 可执行文件。ngspice 不随 Skill 打包。

```powershell
<runtime> simulate D:\Review\power.cir --out D:\AgentArtifacts\PowerNominal --ngspice C:\Tools\ngspice\ngspice.exe --timeout 120 --pretty
```

`--timeout` 单位为秒，必须是大于零的有限数值，默认 `120`。JSON 接口使用：

```json
{
  "action": "simulation.run",
  "request_id": "power-nominal-001",
  "deck_path": "D:\\Review\\power.cir",
  "output_dir": "D:\\AgentArtifacts\\PowerNominal",
  "ngspice_path": "C:\\Tools\\ngspice\\ngspice.exe",
  "timeout_seconds": 120
}
```

Runtime 使用 `ngspice -b -o <log> <deck>`，工作目录为 deck 所在目录。递归解析 `.include`／`.inc` 和文件形式的 `.lib` 引用，记录 deck 与依赖文件的 SHA-256；缺失依赖会在启动仿真器前报错。

## 3. 保存的证据

- `simulation.json`：输入与依赖哈希、仿真器路径和版本、完整调用参数、退出码、耗时、诊断和产物路径。
- `ngspice.log`：ngspice 批处理日志；只有实际生成时才出现在 `artifacts.log`。
- `ngspice.stdout.txt`／`ngspice.stderr.txt`：实际启动仿真器后保存的进程输出。
- JSON 响应中的同一 `data` 内容。`simulation.run` 的 `read_only` 为 `false`。

## 4. 结果门禁与人工判断

- `status: pass` 只表示本次进程退出码为 0，且未识别到内置失败特征。它不证明数值符合设计目标。
- 非零退出、超时、启动失败、缺失依赖，以及 `singular matrix`、`no convergence`、`timestep too small` 等日志特征均返回 `fail`。不能只凭退出码 0 认定成功。
- 检查日志中的警告、`.print`／`.measure` 结果和波形；把实际测量值与设计限值、数据手册和工况逐项比较。
- 至少按审查需要区分标称、启动、关断、稳态、短路／故障、瞬态及温度／参数角工况。一个工况通过不能外推为全部工况通过。
- 仿真模型和激励必须与原理图审查证据一起引用。`design_review_status` 始终保持 `not_evaluated`，最终硬件结论由人工复核给出。
