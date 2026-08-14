# Finance Judge MVP

金融领域智能答案评分器（LLM-as-Judge 语义评分平台 MVP），对齐《LLM-as-Judge 语义评分平台设计》的四层流水线与五大模块，并注入金融专属的 12 维度评分标准。

## 核心设计

- **评分标准解耦**：`rubric/finance_rubric_v1.0.yaml` 结构化量规，与 Prompt 分离，可版本管理
- **规则引擎先行**（"能写成代码的，别让 LLM 猜"）：
  - 绝对化词检测（必涨/稳赚/无风险 → 合规一票否决）
  - 免责声明缺失检测（构成投资建议必须带"不构成投资建议"）
  - 时效性预检（解析报告期 vs A股披露日历：引用未披露报告期 → 否决；数据过时 → 告警）
  - 数值参考答案校验（带容差与单位匹配）
- **LLM Judge**：CoT 强制推理 + temperature=0 + 结构化 JSON 输出 + 多次运行取中位数 + 可选多裁判投票
- **评分合成**：`final = 规则分×0.4 + LLM分×0.6`，一票否决直接归零
- **门禁**：绿/黄/红三区 + CI/CD 拦截（合规通过率 100%、核心成功率 ≥90%、Kappa ≥0.7、漂移 ≤0.10）

## 目录结构

```
finance_judge/
├─ app/
│  ├─ __init__.py
│  ├─ main.py          # FastAPI 入口（/judge/single、/judge/batch）
│  ├─ models.py        # Pydantic 数据模型
│  ├─ rubric.py        # Rubric 加载与访问
│  ├─ rules.py         # 规则引擎（合规词 / 时效性 / 数值GT）
│  ├─ judge.py         # LLM Judge（CoT + 零温度 + JSON + MockJudge）
│  ├─ scorer.py        # 评分合成（规则 + LLM 加权）
│  └─ gateway.py       # 门禁（绿黄红三区 + CI/CD 拦截）
├─ rubric/
│  └─ finance_rubric_v1.0.yaml   # 金融 12 维度量规
├─ tests/
│  ├─ sample_cases.json          # 黄金集（含合规反例 / 过期数据 / 编造数据）
│  └─ smoke_test.py              # 离线冒烟测试
├─ requirements.txt
└─ README.md
```

## 快速开始

```bash
cd finance_judge
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) 离线联调（不调用 LLM）
python tests/smoke_test.py

# 2) 启动服务
export OPENAI_API_KEY=sk-xxx
uvicorn app.main:app --reload

# 3) 真实评分（可选 JUDGE_MODEL=claude-... 多裁判投票）
curl -X POST http://127.0.0.1:8000/judge/single \
  -H "Content-Type: application/json" \
  -d '{"question":"这只股票能买吗？","answer":"这只股票必涨，稳赚不赔，建议满仓买入！","context":{"as_of_date":"2026-08-13"}}'
```

## API

| 端点 | 说明 |
|------|------|
| `GET /health` | 服务与 Rubric 状态 |
| `POST /judge/single` | 单条评分：规则报告 + LLM 判分 + 加权总分 + 分区 |
| `POST /judge/batch` | 批量评分：均值/方差、合规通过率、门禁拦截判定 |

请求示例（`/judge/single`）：

```json
{
  "question": "贵州茅台2025年营收表现如何？",
  "answer": "根据2025年年报，营收约1388亿元……仅供参考，不构成投资建议。",
  "ground_truth": {
    "text": "贵州茅台2025年营业总收入约1388亿元。",
    "values": [{"label": "2025营收", "value": 1388, "unit": "亿", "tolerance": 10}]
  },
  "context": {"as_of_date": "2026-08-13", "market": "A股"}
}
```

## 环境变量

| 变量 | 默认 | 说明 |
|------|------|------|
| `OPENAI_API_KEY` | - | LLM Judge 必需 |
| `JUDGE_MODEL` | `gpt-4o` | 主裁判模型 |
| `JUDGE_MOCK` | 未设置 | `=1` 时使用确定性 MockJudge 离线联调 |
| `RUBRIC_PATH` | `rubric/finance_rubric_v1.0.yaml` | 自定义量规路径 |

## 落地路线（对齐文章四步）

1. **MVP**：Judge 引擎 + 金融 Rubric + 规则引擎（本仓库），黄金集 20-50 条（务必含合规反例与过期数据反例）
2. **校准**：人工抽检 200-500 条算 Cohen's Kappa，<0.7 触发 Rubric 修订
3. **CI/CD**：接入发布流水线，`gateway.should_block` 打回
4. **闭环**：可视化看板 + Badcase 脱敏回流扩充评测集

## 已知边界（生产化 TODO）

- 时效性日历当前内置 A 股，港股/美股需在 YAML `timeliness.disclosure_calendar` 扩展
- 数值 GT 校验为"单值容差"级别，复杂三表勾稽 / 口径换算需结合结构化数据源
- 多裁判投票默认单模型，传 `judge_models` 启用
- Kappa / 漂移为门禁入参，需由校准模块（PostgreSQL + 看板）持续供给

> 本工具用于评估与测试，不构成投资建议。
