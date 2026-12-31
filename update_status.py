#!/usr/bin/env python3
"""
更新运行状态追踪器。
workflow 的每个步骤在完成后调用:

  python3 update_status.py --step "lilu_13f" --status ok
  python3 update_status.py --step "lilu_prices" --status fail --msg "Finnhub timeout"
  python3 update_status.py --init   # 在 workflow 开始时初始化新的 run 记录

状态文件: run_status.json
格式:
{
  "runs": [
    {
      "run_id": "2026-07-05T14:00:00Z",
      "trigger": "schedule",
      "steps": {
        "lilu_13f":     {"status": "ok",   "ts": "...", "msg": ""},
        "lilu_prices":  {"status": "fail", "ts": "...", "msg": "Finnhub timeout"},
        ...
      }
    },
    ...
  ]
}
最多保留 30 条历史记录。
"""

import json, os, sys, re
from datetime import datetime, timezone

STATUS_FILE = "run_status.json"
MAX_RUNS    = 30

# 所有步骤的显示名（用于前端）
STEP_LABELS = {
    "vinall_13f":      "罗布·维纳尔 13F",
    "vinall_prices":   "罗布·维纳尔 股价",
    "lilu_13f":        "李录 13F",
    "lilu_prices":     "李录 股价",
    "pabrai_13f":      "Pabrai 13F",
    "pabrai_prices":   "Pabrai 股价",
    "duan_13f":        "段永平 13F",
    "duan_prices":     "段永平 股价",
    "tepper_13f":      "Tepper 13F",
    "tepper_prices":   "Tepper 股价",
    "webb_prices":     "Webb 股价",
    "webb_holdings":   "Webb 港股持仓",
    "buffett_13f":     "巴菲特 13F",
    "akre_greenberg_13f": "Akre/Greenberg 13F",
    "buffett_prices":  "巴菲特 股价",
    "akre_prices":     "Akre 股价",
    "greenberg_prices":"Greenberg 股价",
    "metadata":        "元数据富化",
    "hk_disclosures":  "港股披露监控",
    "spinoff_hk":      "港股分拆",
    "spinoff_us":      "美股分拆",
    "hk_privatization": "港股私有化",
    "spinoff_prices":  "分拆股价刷新",
    "greenblatt_notes":"格林布拉特点评",
    "resolve_cusip":   "股票代码补齐",
    "validation":      "发布前数据校验",
    "pipeline":        "更新流程",
    "publication":     "数据发布",
}

def load():
    if os.path.exists(STATUS_FILE):
        try:
            with open(STATUS_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {"runs": []}

def save(data):
    with open(STATUS_FILE, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def init_run(trigger):
    data = load()
    run_id = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    new_run = {
        "schemaVersion": 2,
        "run_id":  run_id,
        "trigger": trigger,
        "steps":   {},
    }
    if os.environ.get('GITHUB_RUN_ID') and os.environ.get('GITHUB_REPOSITORY'):
        new_run['workflowUrl'] = (f"https://github.com/{os.environ['GITHUB_REPOSITORY']}"
                                  f"/actions/runs/{os.environ['GITHUB_RUN_ID']}")
    data["runs"].insert(0, new_run)
    data["runs"] = data["runs"][:MAX_RUNS]
    save(data)
    print(f"✅ Initialized run: {run_id}")

def update_step(step, status, msg="", historical_notice=None, history_scope_checked=False):
    data = load()
    if not data["runs"]:
        # 防御性：如果没有初始化过，自动创建
        init_run("unknown")
        data = load()
    current_run = data["runs"][0]
    previous = current_run["steps"].get(step, {})
    notices = list(previous.get("historicalNotices", []))
    if historical_notice and historical_notice not in notices:
        notices.append(historical_notice)
    if previous.get("status") == "fail" and history_scope_checked:
        status, msg = "fail", previous.get("msg", "") + ("；" + msg if msg else "")
    elif status == "warn" and (previous.get("status") == "warn" or (previous.get("status") == "info" and notices)) and previous.get("msg"):
        msg = previous["msg"] if msg in previous["msg"] else previous["msg"] + "；" + msg
    elif historical_notice and previous.get("status") in ("warn", "info") and previous.get("msg"):
        # Preserve mixed historical warnings and informational research notices.
        msg = previous["msg"] if msg in previous["msg"] else previous["msg"] + "；" + msg
        if previous["status"] == "warn":
            status = "warn"
    elif status == "info" and previous.get("status") in ("warn", "fail"):
        status, msg = previous["status"], previous.get("msg", "")
    # A successful process can still have unavailable optional AI features.
    if status == "ok" and previous.get("status") in ("warn", "info"):
        status, msg = previous["status"], previous.get("msg", "AI 更新不完整，保留已有内容")
    current_run["steps"][step] = {
        "status": status,  # "ok" | "info" | "warn" | "fail" | "skip"
        "ts":     datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "msg":    msg,
        "label":  STEP_LABELS.get(step, step),
    }
    if notices or history_scope_checked or "historicalNotices" in previous:
        current_run["steps"][step]["historicalNotices"] = notices
    save(data)
    icon = "ℹ️" if status == "info" else "✅" if status == "ok" else ("⚠️" if status in ("skip", "warn") else "❌")
    print(f"{icon} Step [{step}] → {status}" + (f": {msg}" if msg else ""))


def record_ai_warning(step, code=None):
    """Record only during an initialized workflow, never during imports or local tests."""
    if os.environ.get("TRACK_RUN_STATUS") != "1" or not load().get("runs"):
        return
    reasons = {401: "AI 密钥认证失败", 402: "AI 余额不足", "missing_key": "未配置 AI 密钥"}
    reason = reasons.get(code, "AI 请求失败或模型不可用")
    update_step(os.environ.get("RUN_STATUS_STEP", step), "warn",
                reason + "；相关内容未完整更新，保留已有内容")


def record_source_notice(step, message):
    if os.environ.get("TRACK_RUN_STATUS") == "1" and load().get("runs"):
        update_step(step, "info", message)


def record_source_warning(step, message):
    """Expose incomplete source reads without discarding the last good evidence."""
    if os.environ.get("TRACK_RUN_STATUS") == "1" and load().get("runs"):
        update_step(step, "warn", message)


def record_historical_source_notice(step, investor, latest, previous, periods, kind, message, status="warn"):
    """Attach historical scope only when independently fetched latest and comparator are newer."""
    if os.environ.get("TRACK_RUN_STATUS") != "1" or not load().get("runs"):
        return
    def quarter(q):
        return isinstance(q, str) and re.fullmatch(r"\d{4} Q[1-4]", q) is not None
    valid_owner = step == investor + "_13f" or (step == "akre_greenberg_13f" and investor in ("akre", "greenberg"))
    periods = list(periods)
    historical = (valid_owner and kind in ("amendment", "gap") and quarter(latest) and quarter(previous)
                  and previous < latest and bool(periods) and len(set(periods)) == len(periods)
                  and all(quarter(p) and p < previous for p in periods))
    notice = ({"investor": investor, "latestQuarter": latest, "previousQuarter": previous,
               "periods": sorted(periods), "kind": kind, "message": message} if historical else None)
    update_step(step, status if historical else "warn", message, historical_notice=notice, history_scope_checked=True)


def finish_run():
    data = load()
    if not data["runs"]:
        raise ValueError("Run status has not been initialized")
    data["runs"][0]["completedAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save(data)

def main():
    args = sys.argv[1:]
    if "--finish" in args:
        finish_run()
        return
    if "--init" in args:
        trigger = "schedule"
        if "--trigger" in args:
            idx = args.index("--trigger")
            trigger = args[idx + 1] if idx + 1 < len(args) else "schedule"
        init_run(trigger)
        return

    step   = None
    status = None
    msg    = ""
    for i, a in enumerate(args):
        if a == "--step"   and i + 1 < len(args): step   = args[i + 1]
        if a == "--status" and i + 1 < len(args): status = args[i + 1]
        if a == "--msg"    and i + 1 < len(args): msg    = args[i + 1]

    if not step or not status:
        print("Usage: python3 update_status.py --step <name> --status <ok|fail|skip> [--msg <message>]", file=sys.stderr)
        print("       python3 update_status.py --init [--trigger schedule|workflow_dispatch]", file=sys.stderr)
        sys.exit(1)

    update_step(step, status, msg)

if __name__ == "__main__":
    main()
