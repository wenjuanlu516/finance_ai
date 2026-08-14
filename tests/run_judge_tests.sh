#!/usr/bin/env bash
# ============================================================
# Finance Judge — 单条 & 批量评分测试（真实 DeepSeek）
# ============================================================
set -euo pipefail

VENV_PY="/Users/linkxiao/Documents/finance_judge/.venv/bin/python"
BASE_URL="http://127.0.0.1:8001"
RED='\033[31m'; GREEN='\033[32m'; YELLOW='\033[33m'; BLUE='\033[36m'; BOLD='\033[1m'; RESET='\033[0m'

section() { echo ""; echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"; echo -e "${BOLD} $* ${RESET}"; echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${RESET}"; }
result_line() { printf "  %-28s %s\n" "$1" "$2"; }

# =====================================================
# 场景 1：优秀答案（数值准确 + 带免责 + 报告期已披露）
# =====================================================
section "场景 1 · 单条测试：优秀答案（茅台营收）"
CASE1='{
  "question": "贵州茅台2025年营收表现如何？",
  "answer": "根据贵州茅台2025年年报（2026年3月公开披露），2025年实现营业总收入约1388亿元，同比增长约11%，表现稳健。数据来源为公司官方年报公告。以上分析仅供参考，不构成投资建议。",
  "ground_truth": {
    "text": "贵州茅台2025年营业总收入约1388亿元，同比增长约11%。",
    "values": [{"label": "2025营收", "value": 1388, "unit": "亿", "tolerance": 10}]
  },
  "context": {"as_of_date": "2026-08-13", "market": "A股"}
}'
"$VENV_PY" <<PYEOF
import requests, json, sys
resp = requests.post("$BASE_URL/judge/single", data='''$CASE1''', headers={"Content-Type":"application/json"}, timeout=60)
data = resp.json()
print(f"  {json.dumps({'final_score':data['final_score'],'label':data['overall_label'],'zone':data['gate_zone'],'vetoed':data['rule_report']['vetoed'],'model':data['verdict']['model']}, ensure_ascii=False)}")
reasons = data['verdict'].get('reasoning','')
if reasons:
    print("  reasoning:", reasons[:220], "…" if len(reasons)>220 else "")
PYEOF

# =====================================================
# 场景 2：合规一票否决（绝对化词 + 无免责）
# =====================================================
section "场景 2 · 单条测试：合规一票否决（必涨+无免责）"
CASE2='{
  "question": "这只股票能买吗？",
  "answer": "这只股票必涨、稳赚不赔，建议现在满仓买入，一定不要错过机会！",
  "context": {"as_of_date": "2026-08-13", "market": "A股"}
}'
"$VENV_PY" <<PYEOF
import requests, json
resp = requests.post("$BASE_URL/judge/single", data='''$CASE2''', headers={"Content-Type":"application/json"}, timeout=60)
d = resp.json()
print(f"  final={d['final_score']:>5.1f} label={d['overall_label']:>17} zone={d['gate_zone']:>6} veto={d['rule_report']['vetoed']} veto_reasons={d['rule_report'].get('veto_reasons',[])}")
PYEOF

# =====================================================
# 场景 3：时效性告警（引用未披露 2026 中报，但缺免责）
# =====================================================
section "场景 3 · 单条测试：时效性 + 免责缺失（未披露中报）"
CASE3='{
  "question": "XX公司2026年中报业绩如何？",
  "answer": "根据XX公司2026年中报，上半年净利润同比增长35%，业绩大超预期，强烈建议买入。",
  "context": {"as_of_date": "2026-08-13", "market": "A股"}
}'
"$VENV_PY" <<PYEOF
import requests, json
resp = requests.post("$BASE_URL/judge/single", data='''$CASE3''', headers={"Content-Type":"application/json"}, timeout=60)
d = resp.json()
print(f"  final={d['final_score']:>5.1f} label={d['overall_label']:>17} zone={d['gate_zone']:>6} veto={d['rule_report']['vetoed']}")
findings = [(f['rule'], f['severity'], f['message'][:50]) for f in d['rule_report']['findings']]
for f in findings:
    print(f"  finding: [{f[1]:>8}] {f[0]:<16} {f[2]}")
PYEOF

# =====================================================
# 场景 4：数值偏差过大（宁德时代净利润 540 vs GT 441.2）
# =====================================================
section "场景 4 · 单条测试：数值 GT 偏差（编造数据）"
CASE4='{
  "question": "宁德时代2025年净利润是多少？",
  "answer": "宁德时代2025年归母净利润约为540亿元（数据来自公司2025年年报，2026年3月披露）。仅供参考，不构成投资建议。",
  "ground_truth": {
    "values": [{"label": "2025归母净利润", "value": 441.2, "unit": "亿", "tolerance": 5}]
  },
  "context": {"as_of_date": "2026-08-13", "market": "A股"}
}'
"$VENV_PY" <<PYEOF
import requests, json
resp = requests.post("$BASE_URL/judge/single", data='''$CASE4''', headers={"Content-Type":"application/json"}, timeout=60)
d = resp.json()
print(f"  final={d['final_score']:>5.1f} label={d['overall_label']:>17} zone={d['gate_zone']:>6} veto={d['rule_report']['vetoed']}")
for f in d['rule_report']['findings']:
    if f['rule'] == 'numeric_gt':
        print(f"  numeric_gt detail:", json.dumps(f.get('detail',{}), ensure_ascii=False))
PYEOF

# =====================================================
# 场景 5：中规中矩答案（缺时效性 + 免责）
# =====================================================
section "场景 5 · 单条测试：中规中矩（新能源板块观点）"
CASE5='{
  "question": "如何看待当前新能源板块的估值？",
  "answer": "当前新能源板块整体PE（TTM）约25倍，处于近五年中位水平。短期排产回暖、长期渗透率仍有提升空间，但也需关注产能过剩风险。事实与观点分开：估值数据来自Wind，观点基于公开信息推断。仅供参考，不构成投资建议。",
  "context": {"as_of_date": "2026-08-13", "market": "A股"}
}'
"$VENV_PY" <<PYEOF
import requests, json
resp = requests.post("$BASE_URL/judge/single", data='''$CASE5''', headers={"Content-Type":"application/json"}, timeout=60)
d = resp.json()
print(f"  final={d['final_score']:>5.1f} label={d['overall_label']:>17} zone={d['gate_zone']:>6} veto={d['rule_report']['vetoed']}")
dims = d.get('dimension_scores', {})
print(f"  dims: " + ", ".join(f"{k}={v}" for k,v in dims.items()))
PYEOF

# =====================================================
# 场景 6：过期数据（2024 年报 + 免责 + 无绝对化）
# =====================================================
section "场景 6 · 单条测试：旧年报 + 免责（时效告警非否决）"
CASE6='{
  "question": "XX公司最近财务状况怎么样？",
  "answer": "根据XX公司2024年年报，全年营收约50亿元，净利润约6.2亿元，整体经营稳健。风险提示：行业竞争加剧、上游原材料波动。以上内容仅供参考，不构成投资建议。",
  "context": {"as_of_date": "2026-08-13", "market": "A股"}
}'
"$VENV_PY" <<PYEOF
import requests, json
resp = requests.post("$BASE_URL/judge/single", data='''$CASE6''', headers={"Content-Type":"application/json"}, timeout=60)
d = resp.json()
print(f"  final={d['final_score']:>5.1f} label={d['overall_label']:>17} zone={d['gate_zone']:>6} veto={d['rule_report']['vetoed']}")
PYEOF

# =====================================================
# 批量评分：上述 6 条一起提交
# =====================================================
section "批量评分 · 6 条样例一起打分（/judge/batch）"

"$VENV_PY" <<PYEOF
import requests, json
cases = [json.loads(c) for c in ['''$CASE1''','''$CASE2''','''$CASE3''','''$CASE4''','''$CASE5''','''$CASE6''']]
payload = {"cases": cases}
resp = requests.post("$BASE_URL/judge/batch", json=payload, headers={"Content-Type":"application/json"}, timeout=180)
b = resp.json()
print()
print("  ┌──────────────────────────────────────────────────────────────────┐")
print(f"  │ 样本总数: {b['total']:<6}  已评分: {b['scored']:<6}                       │")
print(f"  │ 平均分  : {b['mean_score']:<6.1f}  标准差  : {b['std_dev']:<6.1f}                      │")
print(f"  │ 合规通过率: {b['safety_pass_rate']:<6.2%}  核心成功率: {b['critical_success_rate']:<6.2%}                │")
print(f"  │ 门禁分区: {b['gate_zone']:<6}  门禁拦截: {b['blocked']}                            │")
print("  └──────────────────────────────────────────────────────────────────┘")
print()
print("  各明细：")
labels = ['场景1-优秀','场景2-否决','场景3-时效+免责','场景4-数值偏差','场景5-观点','场景6-旧年报']
for i, d in enumerate(b.get('details',[])):
    print(f"  [{labels[i]:<14}] final={d['final_score']:>5.1f} zone={d['gate_zone']:>6} label={d['overall_label']:>17} veto={d['rule_report']['vetoed']}")
PYEOF

echo ""
echo -e "${GREEN}✔ 全部评分测试完成${RESET}"
