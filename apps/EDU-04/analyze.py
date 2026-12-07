import csv
import io
import json
from decimal import Decimal, InvalidOperation, localcontext


def read_csv(text, columns, label):
    if not isinstance(text, str) or not text.strip():
        raise ValueError(label + " 不可為空")
    if len(text) > 100000:
        raise ValueError(label + " 超出首版輸入長度限制")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    header = next(reader, [])
    if [x.strip() for x in header] != columns:
        raise ValueError(label + " 欄位須為 " + ",".join(columns))
    rows = []
    for row in reader:
        if not row or all(not x.strip() for x in row):
            continue
        if len(row) != len(columns):
            raise ValueError(label + f" 第 {reader.line_num} 行欄位數錯誤")
        rows.append([x.strip() for x in row])
    if not rows:
        raise ValueError(label + " 無記錄")
    return rows


def number(value, label):
    try:
        n = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(label + " 必須為數字")
    if not n.is_finite() or abs(n) > 1000000 or n.as_tuple().exponent < -4:
        raise ValueError(label + " 必須為有限數字，最多四位小數")
    return n


def name(s, label):
    if not s or len(s) > 80 or any(c in s for c in "\r\n\t"):
        raise ValueError(label + " 不可為空或含換行，最多80字")
    return s


def fmt(n):
    if n is None:
        return "不可計算"
    return f"{n:.4f}".rstrip("0").rstrip(".")


def pct(num, den):
    return num * 100 / den if den else None


def pstr(n):
    return "不可計算" if n is None else f"{n:.2f}%"


def cell(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|").replace("`", "\\`")


def analyze(scores_csv, questions_csv, pass_percent=""):
    if pass_percent is None or str(pass_percent).strip() == "":
        pass_percent = "60"
    threshold = number(pass_percent, "及格百分比")
    if not 0 <= threshold <= 100:
        raise ValueError("及格百分比須介乎0至100")
    q = {}
    kp = {}
    for qid, max_s, point in read_csv(questions_csv, ["question_id", "max_score", "knowledge_point"], "題目表"):
        qid, point = name(qid, "題號"), name(point, "知識點")
        if qid in q:
            raise ValueError("重複題號：" + qid)
        m = number(max_s, "題目滿分")
        if m <= 0:
            raise ValueError("題目滿分必須大於0：" + qid)
        q[qid] = (m, point)
        kp.setdefault(point, []).append(qid)
    if len(q) > 50:
        raise ValueError("首版最多50題")
    marks = {}
    for sid, qid, score in read_csv(scores_csv, ["student_id", "question_id", "score"], "得分表"):
        sid = name(sid, "匿名學生編號")
        if qid not in q:
            raise ValueError("未定義題號：" + qid)
        student = marks.setdefault(sid, {})
        if qid in student:
            raise ValueError("重複學生-題目組合：" + sid + "/" + qid)
        n = None if score == "" else number(score, "得分")
        if n is not None and not 0 <= n <= q[qid][0]:
            raise ValueError("得分超出範圍：" + sid + "/" + qid)
        student[qid] = n
    if len(marks) > 100:
        raise ValueError("首版最多100名學生")
    if not any(v is not None for row in marks.values() for v in row.values()):
        raise ValueError("沒有任何有效得分，請補充資料")
    total_max = sum(m for m, _ in q.values())
    n_students = len(marks)
    complete = {}
    partial = []
    groups = {"需重點鞏固": [], "需針對練習": [], "可拓展挑戰": [], "資料不完整": partial}
    for sid, row in marks.items():
        if any(row.get(qid) is None for qid in q):
            partial.append(sid)
            continue
        total = sum(row.values())
        complete[sid] = total
        group = "需重點鞏固" if total * 100 < 60 * total_max else ("需針對練習" if total * 100 < 80 * total_max else "可拓展挑戰")
        groups[group].append(sid)
    n_complete = len(complete)
    mean = sum(complete.values()) / n_complete if n_complete else None
    passed = sum(total * 100 >= threshold * total_max for total in complete.values())
    pass_rate = pct(passed, n_complete)

    def aggregate(ids):
        actual = Decimal(0)
        possible = Decimal(0)
        valid = missing = 0
        for row in marks.values():
            for qid in ids:
                score = row.get(qid)
                if score is None:
                    missing += 1
                else:
                    valid += 1
                    actual += score
                    possible += q[qid][0]
        return {"earned": fmt(actual), "possible": fmt(possible), "rate": pstr(pct(actual, possible)),
                "valid": valid, "missing": missing}

    question_stats = [{"question_id": qid, "knowledge_point": q[qid][1], **aggregate([qid])} for qid in q]
    point_stats = [{"knowledge_point": point, **aggregate(ids)} for point, ids in kp.items()]
    missing_count = sum(x["missing"] for x in question_stats)
    facts = {"students": n_students, "complete": n_complete, "incomplete": len(partial),
             "questions": len(q), "max_total": fmt(total_max), "mean_complete": fmt(round(mean, 2)) if mean is not None else fmt(None),
             "pass_threshold_percent": fmt(threshold), "passed_complete": passed if n_complete else None,
             "pass_rate_complete": pstr(pass_rate), "missing_cells": missing_count,
             "questions_stats": question_stats, "knowledge_stats": point_stats,
             "group_counts": {k: len(v) for k, v in groups.items()},
             "group_rule": "完整總分率 <60%、60%至不足80%、>=80%；不完整者不分組"}
    lines = ["## 確定性統計（只反映本次測驗）",
             f"- 學生：{n_students}；完整：{n_complete}；不完整：{len(partial)}；缺失得分格：{missing_count}",
             f"- 試卷滿分：{fmt(total_max)}；完整學生平均分：{facts['mean_complete']}",
             f"- 及格標準：{fmt(threshold)}%；完整學生及格率：{pstr(pass_rate)}" + (f"（{passed}/{n_complete}）" if n_complete else ""),
             "- 缺失與缺考未作零分；題目/知識點得分率按有效得分所對應滿分加權。匿名編號僅表示本次學習需要。",
             "", "### 題目統計", "| 題號 | 知識點 | 實得/有效滿分 | 得分率 | 有效格 | 缺失格 |",
             "|---|---|---|---|---|---|"]
    for x in question_stats:
        lines.append(f"| {cell(x['question_id'])} | {cell(x['knowledge_point'])} | {x['earned']}/{x['possible']} | {x['rate']} | {x['valid']} | {x['missing']} |")
    lines += ["", "### 知識點統計", "| 知識點 | 實得/有效滿分 | 得分率 | 有效格 | 缺失格 |", "|---|---|---|---|---|"]
    for x in point_stats:
        lines.append(f"| {cell(x['knowledge_point'])} | {x['earned']}/{x['possible']} | {x['rate']} | {x['valid']} | {x['missing']} |")
    lines += ["", "### 臨時輔導分組及完整成績分布", "固定分組線：60%及80%，獨立於教師設定的及格線。教師確認後使用。"]
    for k, v in groups.items():
        lines.append(f"- {k}（{len(v)}）："+ (", ".join(cell(s) for s in sorted(v)) if v else "無"))
    return "\n".join(lines), json.dumps(facts, ensure_ascii=False)


def run_analysis(scores_csv, questions_csv, pass_percent=""):
    try:
        with localcontext() as ctx:
            ctx.prec = 40
            report, facts = analyze(scores_csv, questions_csv, pass_percent)
        return {"status": "ok", "error": "", "report_md": report, "facts_json": facts}
    except (ValueError, csv.Error, InvalidOperation) as exc:
        return {"status": "error", "error": "資料校驗未通過：" + str(exc), "report_md": "", "facts_json": ""}

# HiAgent entry point: platform supplies handler and may own main().
async def handler(scores_csv=None, questions_csv=None, pass_percent="", **kwargs):
    # Support either named inputs or an input mapping passed as one argument.
    if isinstance(scores_csv, dict) and questions_csv is None:
        params = scores_csv
    elif scores_csv is None and questions_csv is None:
        params = kwargs.get("inputs", kwargs.get("args", kwargs.get("params", kwargs)))
    else:
        return run_analysis(scores_csv, questions_csv, pass_percent)

    if isinstance(params, dict) and "params" in params and isinstance(params["params"], dict):
        params = params["params"]
    if not isinstance(params, dict):
        return {"status": "error", "error": "輸入參數格式錯誤，請檢查代碼節點變量綁定。", "report_md": "", "facts_json": ""}
    return run_analysis(params.get("scores_csv"), params.get("questions_csv"), params.get("pass_percent", ""))
