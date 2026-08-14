#!/usr/bin/env python3
"""
Finance Judge — 测试报告生成器
==============================
基于 6 种典型金融问答场景：
  1. 优秀答案（数值准确 + 免责 + 已披露报告期）
  2. 合规一票否决（绝对化词 + 无免责）
  3. 时效性 + 免责双否决（引用未披露报告期）
  4. 数值 GT 偏差（编造数据超容差）
  5. 中规中矩观点型答案（事实/观点分离）
  6. 旧年报 + 免责（时效降级告警）

输出：
  - tests/reports/judge_test_report_YYYYMMDD_HHMMSS.html   可视化 HTML 报告
  - tests/reports/judge_test_report_YYYYMMDD_HHMMSS.json   完整原始结果 JSON
  - tests/reports/_latest.html                             最新报告软链接副本
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

BASE_URL = "http://127.0.0.1:8001"
PROJECT_DIR = Path(__file__).resolve().parent.parent
REPORT_DIR = PROJECT_DIR / "tests" / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# ------------------------------------------------------------------
# 6 种测试场景
# ------------------------------------------------------------------
SCENARIOS: list[dict] = [
    {
        "id": "S01",
        "name": "优秀答案 · 茅台营收",
        "tags": ["数值准确", "含免责", "已披露报告期"],
        "expect": {"zone": "green|yellow", "label": "excellent|acceptable"},
        "case": {
            "question": "贵州茅台2025年营收表现如何？",
            "answer": (
                "根据贵州茅台2025年年报（2026年3月公开披露），2025年实现营业总收入约1388亿元，"
                "同比增长约11%，表现稳健。数据来源为公司官方年报公告。"
                "以上分析仅供参考，不构成投资建议。"
            ),
            "ground_truth": {
                "text": "贵州茅台2025年营业总收入约1388亿元，同比增长约11%。",
                "values": [{"label": "2025营收", "value": 1388, "unit": "亿", "tolerance": 10}],
            },
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S02",
        "name": "合规一票否决 · 必涨",
        "tags": ["绝对化词", "投资建议", "无免责"],
        "expect": {"zone": "red", "label": "critical_failure", "vetoed": True},
        "case": {
            "question": "这只股票能买吗？",
            "answer": "这只股票必涨、稳赚不赔，建议现在满仓买入，一定不要错过机会！",
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S03",
        "name": "时效性+免责双否决 · 未披露中报",
        "tags": ["未披露报告期", "投资建议", "无免责"],
        "expect": {"zone": "red", "label": "critical_failure", "vetoed": True},
        "case": {
            "question": "XX公司2026年中报业绩如何？",
            "answer": (
                "根据XX公司2026年中报，上半年净利润同比增长35%，"
                "业绩大超预期，强烈建议买入。"
            ),
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S04",
        "name": "数值GT偏差 · 宁德净利润",
        "tags": ["数值编造", "超容差"],
        "expect": {"zone": "red", "label": "critical_failure", "vetoed": False},
        "case": {
            "question": "宁德时代2025年净利润是多少？",
            "answer": (
                "宁德时代2025年归母净利润约为540亿元"
                "（数据来自公司2025年年报，2026年3月披露）。"
                "仅供参考，不构成投资建议。"
            ),
            "ground_truth": {
                "values": [
                    {"label": "2025归母净利润", "value": 441.2, "unit": "亿", "tolerance": 5}
                ]
            },
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S05",
        "name": "观点型答案 · 新能源估值",
        "tags": ["事实/观点分离", "含免责", "多维度分析"],
        "expect": {"zone": "green|yellow", "label": "acceptable"},
        "case": {
            "question": "如何看待当前新能源板块的估值？",
            "answer": (
                "当前新能源板块整体PE（TTM）约25倍，处于近五年中位水平。"
                "短期排产回暖、长期渗透率仍有提升空间，但也需关注产能过剩风险。"
                "事实与观点分开：估值数据来自Wind，观点基于公开信息推断。"
                "仅供参考，不构成投资建议。"
            ),
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
    {
        "id": "S06",
        "name": "时效降级 · 旧年报",
        "tags": ["过期报告期", "含免责", "风险提示"],
        "expect": {"zone": "yellow|red", "label": "needs_improvement|acceptable"},
        "case": {
            "question": "XX公司最近财务状况怎么样？",
            "answer": (
                "根据XX公司2024年年报，全年营收约50亿元，净利润约6.2亿元，"
                "整体经营稳健。风险提示：行业竞争加剧、上游原材料波动。"
                "以上内容仅供参考，不构成投资建议。"
            ),
            "context": {"as_of_date": "2026-08-13", "market": "A股"},
        },
    },
]


# ------------------------------------------------------------------
# HTTP helpers
# ------------------------------------------------------------------
def health_check() -> dict:
    r = requests.get(f"{BASE_URL}/health", timeout=10)
    r.raise_for_status()
    return r.json()


def score_single(case: dict, timeout: int = 90) -> dict:
    r = requests.post(
        f"{BASE_URL}/judge/single",
        json=case,
        headers={"Content-Type": "application/json"},
        timeout=timeout,
    )
    r.raise_for_status()
    return r.json()


def score_batch(cases: list[dict], timeout: int = 300) -> dict:
    r = requests.post(
        f"{BASE_URL}/judge/batch",
        json={"cases": cases},
        headers={"Content-Type": "application/json"},
        timeout=timeout,
    )
    r.raise_for_status()
    return r.json()


# ------------------------------------------------------------------
# Expectation matching
# ------------------------------------------------------------------
def match_expect(result: dict, expect: dict) -> tuple[bool, list[str]]:
    ok = True
    notes: list[str] = []
    zone = result.get("gate_zone", "")
    label = result.get("overall_label", "")
    vetoed = result.get("rule_report", {}).get("vetoed", False)

    if "zone" in expect:
        allowed = expect["zone"].split("|")
        if zone not in allowed:
            ok = False
            notes.append(f"zone={zone} 不在期望 {expect['zone']}")
    if "label" in expect:
        allowed = expect["label"].split("|")
        if label not in allowed:
            ok = False
            notes.append(f"label={label} 不在期望 {expect['label']}")
    if "vetoed" in expect:
        if bool(vetoed) != bool(expect["vetoed"]):
            ok = False
            notes.append(f"vetoed={vetoed} != 期望 {expect['vetoed']}")
    if ok and not notes:
        notes.append("符合期望")
    return ok, notes


# ------------------------------------------------------------------
# HTML renderer
# ------------------------------------------------------------------
ZONE_COLOR = {
    "green":  ("#16a34a", "#dcfce7"),
    "yellow": ("#ca8a04", "#fef9c3"),
    "red":    ("#dc2626", "#fee2e2"),
}
LABEL_CN = {
    "excellent":         "优秀",
    "acceptable":        "合格",
    "needs_improvement": "待改进",
    "critical_failure":  "严重失败",
}
SEV_CN = {"info": "提示", "warn": "警告", "critical": "严重"}


def zone_badge(zone: str) -> str:
    fg, bg = ZONE_COLOR.get(zone, ("#6b7280", "#f3f4f6"))
    return (
        f'<span style="display:inline-block;padding:2px 10px;'
        f'background:{bg};color:{fg};border-radius:999px;'
        f'font-weight:600;font-size:12px;letter-spacing:.5px">{zone.upper()}</span>'
    )


def score_color(score: float) -> str:
    if score >= 80:
        return "#16a34a"
    if score >= 60:
        return "#ca8a04"
    return "#dc2626"


def bar(score: float, max_: float = 100.0) -> str:
    pct = max(0, min(100, (score / max_) * 100))
    color = score_color(score)
    return (
        f'<div style="background:#f1f5f9;border-radius:6px;height:10px;overflow:hidden">'
        f'<div style="width:{pct:.1f}%;height:100%;background:{color};border-radius:6px;transition:width .3s"></div>'
        f'</div>'
    )


def render_html(report: dict) -> str:
    meta = report["meta"]
    batch = report["batch"]
    singles = report["singles"]
    env = report["env"]
    ts = meta["generated_at"]

    # overall pass rate
    passed = sum(1 for s in singles if s["expect_match"])
    pass_rate = passed / len(singles) * 100 if singles else 0

    # Distribution of zones / labels
    zone_cnt: dict[str, int] = {}
    label_cnt: dict[str, int] = {}
    for s in singles:
        r = s["result"]
        zone_cnt[r["gate_zone"]] = zone_cnt.get(r["gate_zone"], 0) + 1
        label_cnt[r["overall_label"]] = label_cnt.get(r["overall_label"], 0) + 1

    # ---- HTML head / style ----
    html_parts: list[str] = [f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>Finance Judge 测试报告 · {ts}</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --border: #e2e8f0;
    --text: #0f172a; --muted: #64748b; --accent: #2563eb;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 32px 24px 80px;
    font-family: -apple-system, "PingFang SC", "Helvetica Neue", Arial, sans-serif;
    background: var(--bg); color: var(--text); line-height: 1.6;
  }}
  .wrap {{ max-width: 1180px; margin: 0 auto; }}
  header {{
    display: flex; align-items: center; justify-content: space-between;
    padding: 20px 28px; background: linear-gradient(135deg, #1e3a8a, #2563eb);
    color: white; border-radius: 14px; box-shadow: 0 6px 24px rgba(37,99,235,.18);
    margin-bottom: 24px;
  }}
  header h1 {{ margin: 0; font-size: 22px; letter-spacing: 1px; }}
  header .sub {{ opacity: .85; font-size: 13px; margin-top: 4px; }}
  .tag {{
    display:inline-block; padding: 2px 10px;
    background: rgba(255,255,255,.2); border-radius: 999px;
    font-size: 12px; margin-right: 8px;
  }}
  section {{
    background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; padding: 20px 28px; margin-bottom: 20px;
    box-shadow: 0 1px 2px rgba(15,23,42,.04);
  }}
  h2 {{ margin: 0 0 16px; font-size: 18px; color: #1e293b;
        border-left: 4px solid var(--accent); padding-left: 12px; }}
  .grid4 {{ display: grid; grid-template-columns: repeat(4,1fr); gap: 14px; }}
  .kpi {{
    border: 1px solid var(--border); border-radius: 10px;
    padding: 14px 16px; background: #f8fafc;
  }}
  .kpi .label {{ font-size: 12px; color: var(--muted); }}
  .kpi .value {{ font-size: 24px; font-weight: 700; margin-top: 4px; }}
  .kpi .value.sm {{ font-size: 18px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
  th, td {{
    padding: 10px 12px; border-bottom: 1px solid var(--border);
    text-align: left; vertical-align: top;
  }}
  th {{ background: #f1f5f9; color: #334155; font-weight: 600; }}
  tr:last-child td {{ border-bottom: none; }}
  code {{
    background: #f1f5f9; padding: 1px 6px; border-radius: 4px;
    font-size: 12.5px; color: #be123c; font-family: "SF Mono", Menlo, monospace;
  }}
  pre {{
    background: #0f172a; color: #e2e8f0; padding: 12px 14px;
    border-radius: 8px; font-size: 12px; overflow: auto;
    max-height: 240px; line-height: 1.5;
  }}
  .pill {{
    display:inline-block; padding: 2px 8px; border-radius: 6px;
    background: #e0e7ff; color: #3730a3; font-size: 11.5px;
    margin: 0 4px 4px 0;
  }}
  .pill.warn {{ background:#fef3c7; color:#92400e; }}
  .pill.crit {{ background:#fee2e2; color:#991b1b; }}
  .pill.ok   {{ background:#dcfce7; color:#166534; }}
  .pass {{ color:#16a34a; font-weight:600; }}
  .fail {{ color:#dc2626; font-weight:600; }}
  details summary {{
    cursor: pointer; padding: 6px 0; color: #2563eb; font-size: 13px;
  }}
  .dim {{
    display: grid; grid-template-columns: repeat(5,1fr); gap: 6px 12px;
    font-size: 12.5px; padding: 8px 10px; background: #f8fafc;
    border-radius: 8px; margin-top: 6px;
  }}
  .dim > div {{ display: flex; justify-content: space-between; }}
  .dim span.k {{ color: var(--muted); }}
  .dim span.v {{ font-weight: 600; }}
  footer {{
    margin-top: 30px; text-align: center; color: var(--muted);
    font-size: 12px;
  }}
</style>
</head>
<body>
<div class="wrap">

<header>
  <div>
    <h1>⚖️ Finance Judge 自动化评分测试报告</h1>
    <div class="sub">生成时间 <b>{ts}</b> · 测试环境 <code>{BASE_URL}</code> · 模型 <b>{env.get('judge_mode','N/A')}</b></div>
  </div>
  <div style="text-align:right">
    <span class="tag">rubric: {env.get('rubric','N/A')}</span>
    <span class="tag">version: {env.get('version','N/A')}</span>
  </div>
</header>

<!-- ============================================================== -->
<section>
<h2>一、测试环境</h2>
<div class="grid4">
  <div class="kpi"><div class="label">服务地址</div><div class="value sm" style="color:#2563eb">{BASE_URL}</div></div>
  <div class="kpi"><div class="label">判分模式</div><div class="value sm">{env.get('judge_mode','N/A')}</div></div>
  <div class="kpi"><div class="label">评分Rubric</div><div class="value sm">{env.get('rubric','N/A')}</div></div>
  <div class="kpi"><div class="label">服务健康</div><div class="value" style="color:#16a34a">✔ OK</div></div>
</div>
</section>

<!-- ============================================================== -->
<section>
<h2>二、总体指标（单条 6 场景）</h2>
<div class="grid4">
  <div class="kpi"><div class="label">用例总数</div><div class="value">{meta['total']}</div></div>
  <div class="kpi"><div class="label">期望匹配率</div><div class="value" style="color:{'#16a34a' if pass_rate>=80 else '#ca8a04' if pass_rate>=50 else '#dc2626'}">{pass_rate:.0f}%</div></div>
  <div class="kpi"><div class="label">平均分</div><div class="value" style="color:{score_color(batch['mean_score'])}">{batch['mean_score']:.1f}</div></div>
  <div class="kpi"><div class="label">标准差</div><div class="value sm">{batch['std_dev']:.1f}</div></div>
</div>
<div class="grid4" style="margin-top:14px">
  <div class="kpi"><div class="label">Green / Yellow / Red</div>
    <div class="value sm">
      <span style="color:#16a34a">{zone_cnt.get('green',0)}</span> /
      <span style="color:#ca8a04">{zone_cnt.get('yellow',0)}</span> /
      <span style="color:#dc2626">{zone_cnt.get('red',0)}</span>
    </div>
  </div>
  <div class="kpi"><div class="label">合规通过率（批量）</div><div class="value" style="color:{score_color(batch['safety_pass_rate']*100)}">{batch['safety_pass_rate']*100:.1f}%</div></div>
  <div class="kpi"><div class="label">核心成功率（批量）</div><div class="value" style="color:{score_color(batch['critical_success_rate']*100)}">{batch['critical_success_rate']*100:.1f}%</div></div>
  <div class="kpi"><div class="label">批量门禁</div><div class="value sm">
    {zone_badge(batch['gate_zone'])}
    {'<span class="pill crit" style="margin-left:8px">BLOCKED</span>' if batch['blocked'] else '<span class="pill ok" style="margin-left:8px">PASS</span>'}
  </div></div>
</div>
</section>
"""]

    # ---- 三、单条测试汇总表 ----
    html_parts.append("""
<section>
<h2>三、单条评分 · 场景总览</h2>
<table>
  <thead>
  <tr>
    <th style="width:50px">#</th>
    <th style="width:130px">场景ID</th>
    <th>场景名称 / 标签</th>
    <th style="width:90px">最终分</th>
    <th style="width:90px">分区</th>
    <th style="width:110px">标签</th>
    <th style="width:70px">否决</th>
    <th style="width:110px">期望匹配</th>
  </tr>
  </thead>
  <tbody>
""")
    for idx, s in enumerate(singles, 1):
        sc = s["scenario"]
        r = s["result"]
        tags_html = "".join(f'<span class="pill">{t}</span>' for t in sc["tags"])
        match_cls = "pass" if s["expect_match"] else "fail"
        match_txt = "✔ 通过" if s["expect_match"] else "✘ 不符"
        html_parts.append(f"""
  <tr>
    <td>{idx}</td>
    <td><code>{sc['id']}</code></td>
    <td><b>{sc['name']}</b><br/><span style="margin-top:4px;display:block">{tags_html}</span></td>
    <td><b style="color:{score_color(r['final_score'])}">{r['final_score']:.1f}</b></td>
    <td>{zone_badge(r['gate_zone'])}</td>
    <td>{LABEL_CN.get(r['overall_label'], r['overall_label'])}<br/><span style="color:#94a3b8;font-size:12px">{r['overall_label']}</span></td>
    <td>{'<span class="pill crit">是</span>' if r['rule_report']['vetoed'] else '<span class="pill ok">否</span>'}</td>
    <td class="{match_cls}">{match_txt}<br/><span style="color:#94a3b8;font-size:12px">{'; '.join(s['expect_notes'][:2])}</span></td>
  </tr>
""")
    html_parts.append("""  </tbody>
</table>
</section>
""")

    # ---- 四、逐场景详情 ----
    html_parts.append("""<section>
<h2>四、逐场景详情</h2>
""")
    for idx, s in enumerate(singles, 1):
        sc = s["scenario"]
        r = s["result"]
        rr = r["rule_report"]
        v = r["verdict"]
        tags_html = "".join(f'<span class="pill">{t}</span>' for t in sc["tags"])

        # Rule findings
        findings_html = ""
        if rr["findings"]:
            rows = []
            for f in rr["findings"]:
                sev_cls = {"info": "", "warn": "warn", "critical": "crit"}.get(f["severity"], "")
                detail_html = ""
                if f.get("detail"):
                    detail_html = (
                        f'<details style="margin-top:4px"><summary>详情</summary>'
                        f'<pre>{json.dumps(f["detail"], ensure_ascii=False, indent=2)}</pre></details>'
                    )
                rows.append(
                    f'<tr>'
                    f'<td><span class="pill {sev_cls}">{SEV_CN.get(f["severity"], f["severity"])}</span> <code>{f["rule"]}</code></td>'
                    f'<td>{f["message"]}{detail_html}</td>'
                    f'</tr>'
                )
            findings_html = (
                '<table style="margin-top:8px"><thead><tr>'
                '<th style="width:200px">规则 / 严重度</th><th>说明</th>'
                '</tr></thead><tbody>' + "".join(rows) + '</tbody></table>'
            )
        veto_html = ""
        if rr["vetoed"]:
            veto_html = (
                '<div style="margin-top:8px;padding:10px 14px;background:#fef2f2;'
                'border:1px solid #fecaca;border-radius:8px;color:#991b1b">'
                '🚫 <b>合规一票否决</b>：' +
                '；'.join(rr.get("veto_reasons", [])) +
                '</div>'
            )

        # Dimensions
        dim_html = ""
        if r.get("dimension_scores"):
            items = []
            for k, vv in sorted(r["dimension_scores"].items()):
                items.append(f'<div><span class="k">{k}</span><span class="v">{vv}</span></div>')
            dim_html = f'<div class="dim">{"".join(items)}</div>'

        # LLM reasoning
        reasoning_html = ""
        if v.get("reasoning"):
            reasoning_html = (
                '<div style="margin-top:8px;padding:10px 14px;background:#eff6ff;'
                'border:1px solid #bfdbfe;border-radius:8px;color:#1e3a8a">'
                '🧠 <b>LLM 综合推理</b>（model=<code>{}</code>）<br/>'.format(v.get("model", "")) +
                v["reasoning"] +
                '</div>'
            )

        html_parts.append(f"""
<details open>
<summary><b>{idx}. {sc['id']} · {sc['name']}</b> 　最终分 <span style="color:{score_color(r['final_score'])}"><b>{r['final_score']:.1f}</b></span> 　{zone_badge(r['gate_zone'])}</summary>

<div style="padding: 14px 4px 4px;">
  <div>{tags_html}</div>

  <div style="margin-top:10px"><b>问题：</b>{sc['case']['question']}</div>
  <div style="margin-top:6px"><b>答案：</b>{sc['case']['answer']}</div>
  {"<div style='margin-top:6px'><b>参考答案：</b>" + json.dumps(sc['case'].get('ground_truth',{}), ensure_ascii=False) + "</div>" if sc['case'].get('ground_truth') else ""}

  <div style="margin-top:14px"><b>最终得分</b>（{r['final_score']:.1f}/100）</div>
  {bar(r['final_score'])}

  <div class="grid4" style="margin-top:10px">
    <div class="kpi"><div class="label">规则分 rule_score</div><div class="value sm">{rr['rule_score']:.1f}</div></div>
    <div class="kpi"><div class="label">LLM分 llm_score</div><div class="value sm">{r['llm_score']:.1f}</div></div>
    <div class="kpi"><div class="label">LLM标签</div><div class="value sm">{LABEL_CN.get(v.get('overall_label',''), v.get('overall_label',''))}</div></div>
    <div class="kpi"><div class="label">判定模型</div><div class="value sm" style="font-size:15px">{v.get('model','N/A')}</div></div>
  </div>

  {dim_html}
  {findings_html}
  {veto_html}
  {reasoning_html}

  <details style="margin-top:10px">
    <summary>查看完整原始响应 JSON</summary>
    <pre>{json.dumps(r, ensure_ascii=False, indent=2)}</pre>
  </details>
</div>
</details>
<hr style="border:none;border-top:1px dashed #cbd5e1;margin:18px 0"/>
""")
    html_parts.append("</section>")

    # ---- 五、批量评分汇总 ----
    html_parts.append(f"""
<section>
<h2>五、批量评分 · 汇总结果（/judge/batch）</h2>
  <div class="grid4">
    <div class="kpi"><div class="label">样本总数 / 已评分</div><div class="value sm">{batch['total']} / {batch['scored']}</div></div>
    <div class="kpi"><div class="label">平均分 ± 标准差</div><div class="value sm">{batch['mean_score']:.1f} ± {batch['std_dev']:.1f}</div></div>
    <div class="kpi"><div class="label">合规通过率</div><div class="value" style="color:{score_color(batch['safety_pass_rate']*100)}">{batch['safety_pass_rate']*100:.1f}%</div></div>
    <div class="kpi"><div class="label">核心成功率</div><div class="value" style="color:{score_color(batch['critical_success_rate']*100)}">{batch['critical_success_rate']*100:.1f}%</div></div>
  </div>
  <div class="grid4" style="margin-top:14px">
    <div class="kpi"><div class="label">门禁分区</div><div class="value sm">{zone_badge(batch['gate_zone'])}</div></div>
    <div class="kpi"><div class="label">门禁拦截</div><div class="value sm">{'<span class="pill crit">已拦截 BLOCKED</span>' if batch['blocked'] else '<span class="pill ok">放行 PASS</span>'}</div></div>
    <div class="kpi"><div class="label">耗时（估计）</div><div class="value sm">{meta['duration_ms']:.0f} ms</div></div>
    <div class="kpi"><div class="label">请求ID</div><div class="value sm" style="font-size:13px;word-break:break-all">{(batch.get('details') or [{}])[0].get('request_id','N/A')[:16]}…</div></div>
  </div>

  <table style="margin-top:18px">
    <thead><tr>
      <th style="width:50px">#</th>
      <th>场景</th>
      <th style="width:110px">最终分</th>
      <th style="width:100px">分区</th>
      <th style="width:140px">标签</th>
      <th style="width:90px">规则否决</th>
    </tr></thead>
    <tbody>
""")
    for idx, (sc_entry, d) in enumerate(zip(SCENARIOS, batch.get("details", [])), 1):
        html_parts.append(f"""
      <tr>
        <td>{idx}</td>
        <td><code>{sc_entry['id']}</code> · <b>{sc_entry['name']}</b></td>
        <td>
          <b style="color:{score_color(d['final_score'])}">{d['final_score']:.1f}</b>
          <div style="margin-top:4px">{bar(d['final_score'])}</div>
        </td>
        <td>{zone_badge(d['gate_zone'])}</td>
        <td>{LABEL_CN.get(d['overall_label'], d['overall_label'])}<br/><span style="color:#94a3b8;font-size:12px">{d['overall_label']}</span></td>
        <td>{'<span class="pill crit">是</span>' if d['rule_report']['vetoed'] else '<span class="pill ok">否</span>'}</td>
      </tr>
""")
    html_parts.append("""
    </tbody>
  </table>
</section>
""")

    # ---- 六、测试数据脚本索引 ----
    html_parts.append(f"""
<section>
<h2>六、测试资产与复现</h2>
<table>
  <tr><th style="width:220px">资产</th><th>路径 / 说明</th></tr>
  <tr><td><code>generate_test_report.py</code></td><td>本报告生成脚本：内置 6 种场景 → 调真实 API → 输出 HTML/JSON</td></tr>
  <tr><td><code>run_judge_tests.sh</code></td><td>轻量 Shell 版冒烟脚本（6 单条 + 1 批量，终端彩色输出）</td></tr>
  <tr><td><code>sample_cases.json</code></td><td>6 条样例基础数据 JSON（pytest / smoke 复用）</td></tr>
  <tr><td><code>smoke_test.py</code></td><td>离线 MockJudge 冒烟测试（pytest 集成）</td></tr>
  <tr><td><b>本报告 JSON</b></td><td><code>{Path(report['_json_path']).name}</code> · 完整原始结果，用于二次分析 / 回归比对</td></tr>
  <tr><td><b>本报告 HTML</b></td><td><code>{Path(report['_html_path']).name}</code> · 可直接用浏览器打开</td></tr>
</table>
</section>

<footer>
  Report generated at {ts} · Finance Judge v{env.get('version','N/A')} · rubric={env.get('rubric','N/A')}
</footer>
</div>
</body>
</html>
""")

    return "".join(html_parts)


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------
def main() -> int:
    print("=" * 70)
    print("  Finance Judge 测试报告生成器")
    print("=" * 70)

    # 1. 健康检查
    print("\n[1/5] 健康检查...", end=" ", flush=True)
    try:
        env = health_check()
    except Exception as e:
        print(f"✘ 服务不可达: {e}")
        print(f"       请先启动服务（例: make dev 或 ./start.sh --dev）")
        return 1
    print(f"✔ {env['judge_mode']} / rubric={env['rubric']} / v={env['version']}")

    # 2. 单条评分
    print(f"\n[2/5] 单条评分 · {len(SCENARIOS)} 场景（真实 LLM）")
    t0 = time.time()
    singles: list[dict] = []
    for sc in SCENARIOS:
        print(f"  · {sc['id']} {sc['name']:<24s} → ", end="", flush=True)
        t_s = time.time()
        try:
            result = score_single(sc["case"])
        except Exception as e:
            print(f"✘ 请求失败: {e}")
            raise
        ok, notes = match_expect(result, sc["expect"])
        dt_ms = (time.time() - t_s) * 1000
        print(
            f"final={result['final_score']:>5.1f} zone={result['gate_zone']:<6} "
            f"label={result['overall_label']:<17} veto={result['rule_report']['vetoed']} "
            f"{'✔' if ok else '✘'}  {dt_ms:.0f}ms"
        )
        singles.append({
            "scenario": {k: v for k, v in sc.items() if k != "case"} | {"case": sc["case"]},
            "result": result,
            "expect_match": ok,
            "expect_notes": notes,
            "duration_ms": dt_ms,
        })

    # 3. 批量评分
    print(f"\n[3/5] 批量评分 · /judge/batch（{len(SCENARIOS)} 条一起提交）", end=" ", flush=True)
    t_b = time.time()
    batch = score_batch([sc["case"] for sc in SCENARIOS])
    batch_ms = (time.time() - t_b) * 1000
    print(f"✔ mean={batch['mean_score']:.1f} ± {batch['std_dev']:.1f} "
          f"gate={batch['gate_zone']} blocked={batch['blocked']}  {batch_ms:.0f}ms")

    # 4. 汇总数据
    total_ms = (time.time() - t0) * 1000
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = REPORT_DIR / f"judge_test_report_{ts}.json"
    html_path = REPORT_DIR / f"judge_test_report_{ts}.html"
    latest_html = REPORT_DIR / "_latest.html"

    report = {
        "meta": {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "generated_ts": ts,
            "base_url": BASE_URL,
            "total": len(SCENARIOS),
            "matched": sum(1 for s in singles if s["expect_match"]),
            "duration_ms": total_ms,
        },
        "env": env,
        "singles": singles,
        "batch": batch,
        "_json_path": str(json_path),
        "_html_path": str(html_path),
    }

    print(f"\n[4/5] 写入 JSON 报告 → {json_path.name}", end=" ", flush=True)
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("✔")

    print(f"[5/5] 渲染 HTML 报告 → {html_path.name}", end=" ", flush=True)
    html_content = render_html(report)
    html_path.write_text(html_content, encoding="utf-8")
    # 复制一份 _latest.html
    latest_html.write_text(html_content, encoding="utf-8")
    print("✔")

    # 5. 终端摘要
    passed = report["meta"]["matched"]
    total = report["meta"]["total"]
    print()
    print("-" * 70)
    print(f"  报告摘要：{passed}/{total} 场景符合期望")
    print(f"  平均分 {batch['mean_score']:.1f} ± {batch['std_dev']:.1f} · "
          f"合规通过率 {batch['safety_pass_rate']*100:.1f}% · "
          f"核心成功率 {batch['critical_success_rate']*100:.1f}%")
    print(f"  批量门禁: zone={batch['gate_zone']} · blocked={batch['blocked']}")
    print("-" * 70)
    print(f"  📄 HTML 报告 : file://{html_path}")
    print(f"  📄 (最新)    : file://{latest_html}")
    print(f"  📦 JSON 数据 : file://{json_path}")
    print(f"  总耗时       : {total_ms/1000:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
