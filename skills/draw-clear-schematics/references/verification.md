# 验证契约与验收门

## 1. 连接契约

复制 `assets/connection-contract.example.json`，使用 UTF-8 JSON。格式版本为 `draw-clear-schematics/connectivity-v1`：

```json
{
  "schema": "draw-clear-schematics/connectivity-v1",
  "ports": [
    {"name": "VIN", "direction": "input", "net": "VIN"}
  ],
  "connections": [
    {"instance": "R1", "pin": "1", "net": "VIN"}
  ]
}
```

规则：

- `ports` 和 `connections` 必须是数组；条目字段均为去除首尾空白后非空的字符串。
- 端口以 `name` 唯一；器件连接以 `(instance, pin)` 唯一。禁止同一物理引脚被静默声明到两个网络。
- `direction` 推荐使用 `input`、`output`、`bidir`、`power`、`passive`；当前格式只要求非空字符串。
- 网络名区分大小写。隔离地、模拟地和功率地必须用真实网络名，不得为了图形方便合并。
- 当前版本只接收上述字段，避免附加语义被签名忽略。需要器件值、额定值或封装时，另建受控数据并单独审查。
- 签名只覆盖连接契约，不证明器件值、引脚编号、额定值、反馈极性、物理布局或安全性正确。

## 2. 连接签名

在技能目录运行：

```bash
python scripts/connectivity_signature.py before.json
python scripts/connectivity_signature.py before.json --compare after.json
```

脚本验证结构后，对端口和器件连接排序并计算规范 JSON 的 SHA-256。单文件模式报告摘要；比较模式报告 `equal`。

- 外观修改前后必须得到相同摘要。
- `equal: false` 时比较进程退出码为 1，必须解释每个网络变化并重新进行电气审查。
- 输入或 JSON 结构错误时退出码为 2。
- 相同摘要只表示契约数据未变，不表示 SVG 线条确实接到了正确引脚。

## 3. SVG 文本与几何筛查

```bash
python scripts/audit_svg.py drawing.svg \
  --expect-text R1 \
  --expect-text "1 kΩ" \
  --expect-text C1 \
  --report audit.json
```

每个关键器件名、值、网络名和端子标签都应重复传入 `--expect-text`。脚本仅使用 Python 标准库，检查：

- SVG 能否解析、文本节点能否提取，以及关键文本是否缺失。
- 基于字体大小和字符宽度的文本包围盒估算：文本重叠和超出 viewBox。
- 带 `wire`、`net`、`route` 类或 `data-net` 属性的直线、折线，以及 path 中 M/L/H/V 直线段形成的长斜线；默认最小报告长度为 40 个 SVG 用户单位，可用 `--diagonal-min-length` 调整。
- 未发现文本节点时提示文字可能已经转为路径，不能据此通过文本验收。

退出码：无 error 为 0；存在 error 为 1；文件或 XML 错误为 2。warning 必须人工复核，不能忽略。

局限：文本框是估算值，字体替换、tspan、旋转和曲线可能造成误报；SVG 渲染器不提供电气语义。斜线检查只覆盖带规定类／属性的对象和有限 path 命令。遗漏一个对象不代表它不存在，未报告斜线也不代表连接合理。

## 4. 后端探测

```bash
python scripts/probe_backends.py
```

报告 Python 库和命令是否存在，并给出后端建议。不自动安装依赖。TeX 命令存在不代表 CircuiTikZ 宏包已经安装，KiCad CLI 存在也不代表项目 ERC 已通过。

## 5. ngspice 仿真与收敛

用户要求仿真，或结论依赖阈值、启动、时序和复位时，阅读 [ngspice.md](ngspice.md)，用同一连接契约建立网表。至少保存仿真器版本、模型等级和来源、激励、日志、测量值、功能断言及未验证范围。

```bash
python scripts/ngspice_runner.py path/to/deck.cir \
  --ngspice /path/to/ngspice \
  --expect-measure i_trip \
  --expect-measure vout_final \
  --report ngspice_report.json
```

- 进程退出码为零只是执行门；还要检查致命收敛模式、测量值有限、分析到达终点以及任务自定义的功能断言。
- 用 `.op`／`.dc`／`.tran` 中适用的分析验证工作点、阈值和完整状态序列；公式与仿真互相交叉核对。
- 功能等效模型必须明确标注，不得冒充厂家模型。典型参数筛查不得称为保证上限或严格最坏情况。
- 先修复拓扑和模型，再调整数值设置；不得通过隐藏错误或无限放宽容差制造“收敛”。
- 随附 `assets/examples/rc_ngspice.cir` 仅用于验证工具链，不能替代目标电路测试。

## 6. 交付前验收门

| 验收门 | 必需证据 | 不能由此推出的结论 |
| --- | --- | --- |
| 网络契约 | 所有电源、地、关键引脚、反馈、隔离开关和外部端口均已列出 | 契约本身正确 |
| 外观修改 | 修改前后连接签名一致；任何差异已解释 | 电气设计正确 |
| 文本 | 关键文本存在，无不可接受的重叠、裁切或缺字 | 字体估算无误或图片清晰 |
| 几何 | 导线不穿器件，无未审查长斜线，连接点和交叉无歧义 | 图形接触等于电气连接 |
| 全图视觉 | 查看完整成图及所有密集区域的原生分辨率局部 | 电路工作 |
| 电气复核 | 按引脚追线，核对反馈极性、工作阶段、公式和额定值 | 仿真、实测或安全认证完成 |
| 仿真与收敛 | 模型等级、版本、网表、完整日志、有限测量值、功能断言和公式交叉核对 | 实际器件性能、额定值、布局、安全或实测达标 |
| 生产设计 | EDA 源文件、库、ERC、封装和项目评审 | “看起来正确”可替代生产验证 |

只要一项适用验收门失败，就修改后重新渲染、仿真和复核。无法执行的检查必须明确标为未验证，不能用“脚本通过”替代。
