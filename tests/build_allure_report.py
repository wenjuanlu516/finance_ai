#!/usr/bin/env python3
"""
解析 allure-results JSON → 生成单文件可视化 HTML 报告（无需 Java / Allure CLI）。

用法：
    .venv/bin/python tests/build_allure_report.py
"""
from __future__ import annotations

import base64
import json
import os
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_DIR / "tests" / "allure-results"
REPORT_DIR = PROJECT_DIR / "tests" / "allure-report"

# ---------------------------------------------------------------------------
# 读取 allure-results
# ---------------------------------------------------------------------------
STATUS_COLOR = {
    "passed":  ("#16a34a", "#dcfce7"),
    "failed":  ("#dc2626", "#fee2e2"),
    "broken":  ("#ea580c", "#ffedd5"),
    "skipped": ("#6b7280", "#f3f4f6"),
}
SEVERITY_ORDER = ["blocker", "critical", "normal", "minor", "trivial"]
LABEL_CN = {
    "excellent": "优秀", "acceptable": "合格",
    "needs_improvement": "待改进", "critical_failure": "严重失败",
}


def load_results() -> list[dict]:
    items: list[dict] = []
    for f in sorted(RESULTS_DIR.glob("*-result.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        d["_file"] = f.name
        items.append(d)
    # 按 start 时间排序
    items.sort(key=lambda x: x.get("start", 0))
    return items


def load_attachment(source: str) -> tuple[str, str]:
    """返回 (content, mime_type)。"""
    p = RESULTS_DIR / source
    if not p.exists():
        return "(附件缺失)", "text/plain"
    raw = p.read_bytes()
    text_types = {".txt", ".json", ".xml", ".csv", ".html"}
    if p.suffix in text_types:
        return raw.decode("utf-8", errors="replace"), "text/plain"
    return base64.b64encode(raw).decode(), "application/octet-stream"


def load_env() -> dict:
    f = RESULTS_DIR / "environment.properties"
    env: dict[str, str] = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    return env


def fmt_ts(ms: int) -> str:
    if not ms:
        return "-"
    return datetime.fromtimestamp(ms / 1000).strftime("%H:%M:%S")


def fmt_dur(ms_start: int, ms_stop: int) -> str:
    d = (ms_stop - ms_start) / 1000
    if d < 60:
        return f"{d:.1f}s"
    return f"{int(d // 60)}m{int(d % 60)}s"


def labels_of(result: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for lb in result.get("labels", []):
        k, v = lb.get("name", ""), lb.get("value", "")
        out.setdefault(k, []).append(v)
    return out


def get_severity(result: dict) -> str:
    for lb in result.get("labels", []):
        if lb.get("name") == "severity":
            return lb.get("value", "normal")
    return "normal"


def render_steps(steps: list[dict], depth: int = 0) -> str:
    if not steps:
        return ""
    parts: list[str] = []
    for s in steps:
        st = s.get("status", "unknown")
        fg, bg = STATUS_COLOR.get(st, ("#6b7280", "#f3f4f6"))
        icon = {"passed": "✔", "failed": "✘", "broken": "!", "skipped": "↷"}.get(st, "?")
        name = s.get("name", "")
        dur = fmt_dur(s.get("start", 0), s.get("stop", 0)) if s.get("start") and s.get("stop") else ""
        indent = "  " * depth
        attachments_html = ""
        for att in s.get("attachments", []):
            content, _ = load_attachment(att.get("source", ""))
            att_name = att.get("name", "attachment")
            is_json = content.strip().startswith("{") or content.strip().startswith("[")
            if is_json:
                try:
                    content = json.dumps(json.loads(content), ensure_ascii=False, indent=2)
                except Exception:
                    pass
            safe = content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            attachments_html += (
                f'<details style="margin-left:{depth*20+16}px;margin-top:4px">'
                f'<summary style="cursor:pointer;color:#2563eb;font-size:12px">📎 {att_name}</summary>'
                f'<pre style="background:#0f172a;color:#e2e8f0;padding:10px;border-radius:6px;'
                f'font-size:11.5px;overflow:auto;max-height:300px;line-height:1.5">{safe}</pre>'
                f'</details>'
            )
        sub_html = render_steps(s.get("steps", []), depth + 1)
        dur_html = f'<span style="color:#94a3b8;font-size:11px;margin-left:8px">{dur}</span>' if dur else ""
        parts.append(
            f'<div style="margin-left:{depth*20}px;padding:4px 0">'
            f'<span style="color:{fg};font-weight:600">{icon}</span> '
            f'<span style="font-size:13px">{name}</span>'
            f'{dur_html}'
            f'</div>'
            f'{attachments_html}'
            f'{sub_html}'
        )
    return "".join(parts)


def extract_score_digest(result: dict) -> str | None:
    """从 steps 的附件中提取 score_digest.txt 内容。"""
    for s in result.get("steps", []):
        for att in s.get("attachments", []):
            if att.get("name") == "score_digest.txt":
                content, _ = load_attachment(att.get("source", ""))
                return content
        # 递归子 steps
        sub = s.get("steps", [])
        for ss in sub:
            for att in ss.get("attachments", []):
                if att.get("name") == "score_digest.txt":
                    content, _ = load_attachment(att.get("source", ""))
                    return content
    return None


def extract_response_body(result: dict) -> dict | None:
    """从嵌套 steps 中提取 response.body JSON。
    批量接口返回 {details: [...]},取 details[0] 作为代表用例展示。
    """
    def _search(steps_list):
        for s in steps_list:
            for att in s.get("attachments", []):
                if att.get("name") == "response.body":
                    content, _ = load_attachment(att.get("source", ""))
                    try:
                        body = json.loads(content)
                        # 批量响应：取第一条 case 作为代表
                        if isinstance(body, dict) and "details" in body and body["details"]:
                            rep = body["details"][0]
                            # 保留批量汇总字段供报告展示
                            rep["_batch_meta"] = {
                                "total": body.get("total"),
                                "scored": body.get("scored"),
                                "mean_score": body.get("mean_score"),
                                "gate_zone": body.get("gate_zone"),
                                "blocked": body.get("blocked"),
                            }
                            return rep
                        return body
                    except Exception:
                        return None
            r = _search(s.get("steps", []))
            if r:
                return r
        return None
    return _search(result.get("steps", []))


# ---------------------------------------------------------------------------
# HTML 渲染
# ---------------------------------------------------------------------------
def build_html(results: list[dict], env: dict) -> str:
    total = len(results)
    passed = sum(1 for r in results if r["status"] == "passed")
    failed = sum(1 for r in results if r["status"] == "failed")
    broken = sum(1 for r in results if r["status"] == "broken")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    pass_rate = passed / total * 100 if total else 0
    total_dur_ms = sum(r.get("stop", 0) - r.get("start", 0) for r in results)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # severity 统计
    sev_cnt: dict[str, int] = {}
    for r in results:
        sev = get_severity(r)
        sev_cnt[sev] = sev_cnt.get(sev, 0) + 1

    sev_cls_map = {"blocker": "fail", "critical": "warn", "normal": "info", "minor": "info"}
    sev_pills_html = "".join(
        f'<span class="pill {sev_cls_map.get(sv, "")} sev-{sv}">{sev_cnt[sv]} {sv}</span>'
        for sv in SEVERITY_ORDER if sv in sev_cnt
    )

    # ---- HTML head ----
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"/>
<title>Finance Judge · Allure 测试报告 · {ts}</title>
<style>
  :root {{--bg:#f8fafc;--card:#fff;--border:#e2e8f0;--text:#0f172a;--muted:#64748b;--accent:#2563eb;}}
  *{{box-sizing:border-box;}}
  body{{margin:0;padding:32px 24px 80px;font-family:-apple-system,"PingFang SC","Helvetica Neue",Arial,sans-serif;
       background:var(--bg);color:var(--text);line-height:1.6;}}
  .wrap{{max-width:1200px;margin:0 auto;}}
  header{{display:flex;align-items:center;justify-content:space-between;padding:20px 28px;
          background:linear-gradient(135deg,#1e3a8a,#2563eb);color:#fff;border-radius:14px;
          box-shadow:0 6px 24px rgba(37,99,235,.18);margin-bottom:24px;}}
  header h1{{margin:0;font-size:22px;letter-spacing:1px;}}
  header .sub{{opacity:.85;font-size:13px;margin-top:4px;}}
  .tag{{display:inline-block;padding:2px 10px;background:rgba(255,255,255,.2);border-radius:999px;font-size:12px;margin-right:8px;}}
  section{{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:20px 28px;margin-bottom:20px;
           box-shadow:0 1px 2px rgba(15,23,42,.04);}}
  h2{{margin:0 0 16px;font-size:18px;color:#1e293b;border-left:4px solid var(--accent);padding-left:12px;}}
  .grid4{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;}}
  .kpi{{border:1px solid var(--border);border-radius:10px;padding:14px 16px;background:#f8fafc;}}
  .kpi .label{{font-size:12px;color:var(--muted);}}
  .kpi .value{{font-size:24px;font-weight:700;margin-top:4px;}}
  .kpi .value.sm{{font-size:18px;}}
  table{{width:100%;border-collapse:collapse;font-size:13.5px;}}
  th,td{{padding:10px 12px;border-bottom:1px solid var(--border);text-align:left;vertical-align:top;}}
  th{{background:#f1f5f9;color:#334155;font-weight:600;}}
  tr:last-child td{{border-bottom:none;}}
  code{{background:#f1f5f9;padding:1px 6px;border-radius:4px;font-size:12.5px;color:#be123c;
        font-family:"SF Mono",Menlo,monospace;}}
  pre{{background:#0f172a;color:#e2e8f0;padding:12px 14px;border-radius:8px;font-size:12px;
       overflow:auto;max-height:300px;line-height:1.5;}}
  .pill{{display:inline-block;padding:2px 8px;border-radius:6px;font-size:11.5px;margin:0 4px 4px 0;}}
  .pill.pass{{background:#dcfce7;color:#166534;}}
  .pill.fail{{background:#fee2e2;color:#991b1b;}}
  .pill.warn{{background:#fef3c7;color:#92400e;}}
  .pill.info{{background:#e0e7ff;color:#3730a3;}}
  details summary{{cursor:pointer;padding:6px 0;color:#2563eb;font-size:13px;}}
  .sev-blocker{{color:#dc2626;font-weight:700;}}
  .sev-critical{{color:#ea580c;font-weight:600;}}
  .sev-normal{{color:#2563eb;}}
  .sev-minor{{color:#64748b;}}
  footer{{margin-top:30px;text-align:center;color:var(--muted);font-size:12px;}}
  .chart-bar{{display:inline-block;height:8px;border-radius:4px;margin-right:2px;}}
</style>
</head>
<body>
<div class="wrap">

<header>
  <div>
    <h1>⚖️ Finance Judge · Allure 测试报告</h1>
    <div class="sub">生成时间 <b>{ts}</b> · 服务 <code style="background:rgba(255,255,255,.15);color:#fff">{env.get('BaseURL','N/A')}</code> · 判分模型 <b>{env.get('JudgeMode','N/A')}</b></div>
  </div>
  <div style="text-align:right">
    <span class="tag">rubric: {env.get('Rubric','N/A')}</span>
    <span class="tag">version: {env.get('ServiceVersion','N/A')}</span>
  </div>
</header>

<!-- 环境信息 -->
<section>
<h2>一、测试环境</h2>
<div class="grid4">
  <div class="kpi"><div class="label">服务地址</div><div class="value sm" style="color:#2563eb">{env.get('BaseURL','N/A')}</div></div>
  <div class="kpi"><div class="label">判分模式</div><div class="value sm">{env.get('JudgeMode','N/A')}</div></div>
  <div class="kpi"><div class="label">Rubric / 版本</div><div class="value sm">{env.get('Rubric','N/A')} / v{env.get('ServiceVersion','N/A')}</div></div>
  <div class="kpi"><div class="label">Python / 平台</div><div class="value sm" style="font-size:15px">{env.get('Python','N/A')} / {env.get('Platform','N/A')}</div></div>
</div>
</section>

<!-- 总览 KPI -->
<section>
<h2>二、测试总览</h2>
<div class="grid4">
  <div class="kpi"><div class="label">用例总数</div><div class="value">{total}</div></div>
  <div class="kpi"><div class="label">通过率</div><div class="value" style="color:{'#16a34a' if pass_rate>=80 else '#ca8a04' if pass_rate>=50 else '#dc2626'}">{pass_rate:.0f}%</div></div>
  <div class="kpi"><div class="label">通过 / 失败 / 跳过</div><div class="value sm">
    <span style="color:#16a34a">{passed}</span> /
    <span style="color:#dc2626">{failed}</span> /
    <span style="color:#6b7280">{skipped}</span>
  </div></div>
  <div class="kpi"><div class="label">总耗时</div><div class="value sm">{fmt_dur(0, total_dur_ms)}</div></div>
</div>
<div style="margin-top:14px;font-size:13px;color:var(--muted)">
  严重度分布：
  {sev_pills_html}
</div>
</section>
"""

    # ---- 用例列表表 ----
    html += """
<section>
<h2>三、用例列表</h2>
<table>
  <thead><tr>
    <th style="width:40px">#</th>
    <th style="width:80px">状态</th>
    <th>用例名称</th>
    <th style="width:80px">严重度</th>
    <th style="width:80px">耗时</th>
    <th style="width:100px">开始时间</th>
  </tr></thead>
  <tbody>
"""
    for idx, r in enumerate(results, 1):
        st = r["status"]
        fg, _ = STATUS_COLOR.get(st, ("#6b7280", "#f3f4f6"))
        icon = {"passed": "✔ passed", "failed": "✘ failed", "broken": "! broken", "skipped": "↷ skipped"}.get(st, st)
        sev = get_severity(r)
        dur = fmt_dur(r.get("start", 0), r.get("stop", 0))
        html += (
            f'<tr>'
            f'<td>{idx}</td>'
            f'<td><span class="pill {"pass" if st=="passed" else "fail"}" style="color:{fg}">{icon}</span></td>'
            f'<td><b>{r.get("name","")}</b></td>'
            f'<td><span class="sev-{sev}">{sev}</span></td>'
            f'<td>{dur}</td>'
            f'<td>{fmt_ts(r.get("start",0))}</td>'
            f'</tr>'
        )
    html += """  </tbody>
</table>
</section>
"""

    # ---- 逐用例详情 ----
    html += '<section>\n<h2>四、逐用例详情</h2>\n'
    for idx, r in enumerate(results, 1):
        st = r["status"]
        fg, bg = STATUS_COLOR.get(st, ("#6b7280", "#f3f4f6"))
        icon = {"passed": "✔", "failed": "✘", "broken": "!", "skipped": "↷"}.get(st, "?")
        sev = get_severity(r)
        dur = fmt_dur(r.get("start", 0), r.get("stop", 0))
        labels = labels_of(r)
        tags = labels.get("tag", [])
        features = labels.get("feature", [])
        stories = labels.get("story", [])

        # 提取评分摘要
        digest = extract_score_digest(r) or ""
        digest_safe = digest.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        # 提取 response body 关键字段
        resp = extract_response_body(r)
        score_html = ""
        if resp:
            fs = resp.get("final_score", 0)
            zone = resp.get("gate_zone", "")
            label = resp.get("overall_label", "")
            vetoed = resp.get("rule_report", {}).get("vetoed", False)
            llm_score = resp.get("llm_score", 0)
            rule_score = resp.get("rule_report", {}).get("rule_score", 0)
            model = resp.get("verdict", {}).get("model", "")
            reasoning_len = len(resp.get("verdict", {}).get("reasoning", "") or "")
            batch_meta = resp.get("_batch_meta")  # 批量用例的汇总信息
            zfg, zbg = {
                "green": ("#16a34a", "#dcfce7"),
                "yellow": ("#ca8a04", "#fef9c3"),
                "red": ("#dc2626", "#fee2e2"),
            }.get(zone, ("#6b7280", "#f3f4f6"))
            veto_pill = '<span class="pill fail">🚫 否决</span>' if vetoed else '<span class="pill pass">无否决</span>'

            # LLM 调用证据：模型名 + LLM 分 + reasoning 长度
            if model and model != "mock-judge":
                llm_pill = (
                    f'<span class="pill pass">🤖 LLM: {model}</span>'
                    f'<span class="pill info">llm_score={llm_score:.1f}</span>'
                    f'<span class="pill info">reasoning={reasoning_len}字</span>'
                )
            elif model == "mock-judge":
                llm_pill = '<span class="pill warn">🤖 MockJudge（未调 LLM）</span>'
            else:
                llm_pill = '<span class="pill warn">未调 LLM（纯接口测试）</span>'

            # 批量用例额外显示汇总
            batch_pill = ""
            if batch_meta:
                batch_pill = (
                    f'<span class="pill info">批量: {batch_meta["scored"]}/{batch_meta["total"]} 条</span>'
                    f'<span class="pill info">mean={batch_meta["mean_score"]}</span>'
                    f'<span class="pill {"fail" if batch_meta["blocked"] else "pass"}">'
                    f'{"🚫 拦截" if batch_meta["blocked"] else "✓ 放行"}</span>'
                    f'<span style="font-size:11px;color:var(--muted)">（下为首条 case 详情）</span>'
                )

            score_html = (
                f'<div style="display:flex;gap:8px;align-items:center;margin:8px 0;flex-wrap:wrap">'
                f'<span style="font-size:28px;font-weight:700;color:{zfg}">{fs:.1f}</span>'
                f'<span style="padding:2px 10px;background:{zbg};color:{zfg};border-radius:999px;font-weight:600;font-size:12px">{zone.upper()}</span>'
                f'<span style="font-size:14px">{LABEL_CN.get(label, label)}</span>'
                f'{veto_pill}'
                f'<span class="pill info">rule_score={rule_score:.1f}</span>'
                f'{llm_pill}'
                f'</div>'
                f'{batch_pill}'
            )

        tags_html = "".join(f'<span class="pill info">{t}</span>' for t in tags)
        feat_html = "".join(f'<span class="pill pass">{f}</span>' for f in features)
        story_html = "".join(f'<span class="pill warn">{s}</span>' for s in stories)

        html += f"""
<details open>
<summary><span style="color:{fg};font-weight:700">{icon}</span> <b>{idx}. {r.get('name','')}</b>
  <span style="color:var(--muted);font-size:12px;margin-left:8px">[{sev}] · {dur}</span></summary>
<div style="padding:12px 4px">
  {tags_html} {feat_html} {story_html}
  {score_html}
"""
        if digest_safe:
            html += f'<pre style="margin-top:8px">{digest_safe}</pre>'
        html += '<div style="margin-top:10px;font-size:13px;color:var(--muted);font-weight:600">📋 执行步骤</div>'
        html += render_steps(r.get("steps", []))

        # 状态详情（失败时）
        if st == "failed" and r.get("statusDetails"):
            sd = r["statusDetails"]
            trace = sd.get("trace", "")
            msg = sd.get("message", "")
            html += f'<details style="margin-top:10px"><summary style="color:#dc2626">🔴 失败详情</summary>'
            if msg:
                html += f'<pre style="border:1px solid #fecaca;background:#fef2f2;color:#991b1b">{msg}</pre>'
            if trace:
                html += f'<pre>{trace[:3000]}</pre>'
            html += '</details>'

        html += '</div></details>\n<hr style="border:none;border-top:1px dashed #cbd5e1;margin:18px 0"/>\n'

    html += '</section>\n'

    # ---- footer ----
    html += f"""
<footer>
  Report generated at {ts} · Finance Judge · {total} tests · {passed} passed · {failed} failed
</footer>
</div>
</body>
</html>"""
    return html


# ---------------------------------------------------------------------------
def main() -> int:
    if not RESULTS_DIR.is_dir() or not any(RESULTS_DIR.glob("*-result.json")):
        print(f"✖ 未找到 allure-results 结果文件：{RESULTS_DIR}")
        print("  请先运行：make test-allure")
        return 1

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    results = load_results()
    env = load_env()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    html = build_html(results, env)

    final_html = REPORT_DIR / f"allure-report_{ts}.html"
    latest = REPORT_DIR / "_latest.html"
    final_html.write_text(html, encoding="utf-8")
    latest.write_text(html, encoding="utf-8")

    passed = sum(1 for r in results if r["status"] == "passed")
    total = len(results)
    print(f"✔ Allure HTML 报告生成成功（{passed}/{total} passed）")
    print(f"    📄 {final_html}  ({final_html.stat().st_size / 1024:.1f} KB)")
    print(f"    📄 latest copy : {latest}")
    print()
    print(f"  预览（HTTP，避免 file:// 限制）：")
    print(f"    .venv/bin/python -m http.server 19999 -d tests/allure-report -b 127.0.0.1")
    print(f"    → http://127.0.0.1:19999/_latest.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
