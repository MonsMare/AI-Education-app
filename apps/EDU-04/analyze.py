import csv
import io
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation, localcontext



# Deterministic input normalization. The analysis contract remains unchanged.
ALIASES = {
    "question_id": {"question_id", "question id", "題號", "题号", "題目編號", "题目编号", "題目id", "题目id"},
    "max_score": {"max_score", "max score", "滿分", "满分", "題目滿分", "题目满分", "分值"},
    "knowledge_point": {"knowledge_point", "knowledge point", "知識點", "知识点", "主知識點", "主知识点"},
    "student_id": {"student_id", "student id", "學生編號", "学生编号", "匿名編號", "匿名编号", "匿名學生編號", "匿名学生编号"},
    "score": {"score", "得分", "實得分", "实得分", "實得", "实得"},
}


def header_key(s):
    normalized = unicodedata.normalize("NFKC", s).strip().casefold()
    for canonical, aliases in ALIASES.items():
        if normalized in aliases:
            return canonical
    return None


def read_table(text, columns, label, question_ids=None):
    if not isinstance(text, str) or not text.strip():
        raise ValueError(label + " 不可為空（須提供表格文字）")
    if len(text) > 100000:
        raise ValueError(label + " 超出首版輸入長度限制")
    text = text.strip("\r\n ").lstrip("\ufeff").strip("\r\n ")
    # Accept a JSON-encoded string from a text transport.
    if text.startswith('"') and text.endswith('"'):
        try:
            decoded = json.loads(text)
            if isinstance(decoded, str):
                text = decoded.strip("\r\n ").lstrip("\ufeff").strip("\r\n ")
        except json.JSONDecodeError:
            pass
    # Only unwrap an entire Markdown code fence, never extract a partial table.
    fenced = re.fullmatch(r"\x60{3}(?:csv|tsv|text|markdown|md)?[ \t]*\r?\n(.*?)\r?\n\x60{3}", text, re.S | re.I)
    if fenced:
        text = fenced.group(1).strip("\r\n ").lstrip("\ufeff").strip("\r\n ")
    if "\n" not in text and "\r" not in text and r"\n" in text:
        text = text.replace(r"\r\n", "\n").replace(r"\n", "\n")
    candidates = []
    # Markdown pipe table: require a valid separator row, and no other prose.
    if text.startswith("|"):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) >= 3 and all(line.startswith("|") and line.endswith("|") for line in lines):
            def md_cells(line):
                return [v.replace(r"\|", "|").strip() for v in re.split(r"(?<!\\)\|", line[1:-1])]
            table = [md_cells(line) for line in lines]
            if len(table[1]) == len(table[0]) and all(re.fullmatch(r":?-{3,}:?", v) for v in table[1]):
                candidates.append(("Markdown", [table[0]] + table[2:]))
    for delimiter, kind in [(",", "CSV"), ("\t", "TSV"), (";", "分號表格"), ("，", "全形逗號表格")]:
        try:
            table = list(csv.reader(io.StringIO(text), delimiter=delimiter, strict=True))
            table = [[v.strip() for v in row] for row in table if row and any(v.strip() for v in row)]
            if table:
                candidates.append((kind, table))
        except csv.Error:
            continue

    accepted = []
    for kind, table in candidates:
        header = [v.strip().lstrip("\ufeff") for v in table[0]]
        mapped = [header_key(v) for v in header]
        mode = None
        if len(header) == len(columns) and set(mapped) == set(columns):
            indices = [mapped.index(c) for c in columns]
            mode = "long"
        elif question_ids is not None and mapped.count("student_id") == 1:
            sid_index = mapped.index("student_id")
            other = [v for i, v in enumerate(header) if i != sid_index]
            if len(other) == len(question_ids) and len(set(other)) == len(other) and set(other) == set(question_ids):
                mode = "wide"
        if not mode:
            continue
        if not table[1:]:
            raise ValueError(label + " 無記錄")
        rows = []
        for line, row in enumerate(table[1:], 2):
            if len(row) != len(header):
                raise ValueError(label + f" 第 {line} 筆表格記錄欄位數不符（預期 {len(header)}，取得 {len(row)}）")
            if mode == "long":
                rows.append([row[i].strip() for i in indices])
            else:
                for qid in question_ids:
                    rows.append([row[sid_index].strip(), qid, row[header.index(qid)].strip()])
        accepted.append(rows)
    if not accepted:
        hint = "；或使用匿名學生編號加上題目表全部題號的橫向成績表" if question_ids is not None else ""
        raise ValueError(label + " 無法識別表格欄位。須包含 " + "、".join(columns) +
                         "（可用對應中英文欄名，順序不限）" + hint +
                         "。支援 CSV、TSV、分號及完整 Markdown 表格；請確認表頭、分隔符及換行，勿傳檔案網址或檔名。")
    if any(rows != accepted[0] for rows in accepted[1:]):
        raise ValueError(label + " 存在多種不一致的解析結果，請改用明確 CSV 或 TSV")
    return accepted[0]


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
    for qid, max_s, point in read_table(questions_csv, ["question_id", "max_score", "knowledge_point"], "題目表"):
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
    for sid, qid, score in read_table(scores_csv, ["student_id", "question_id", "score"], "得分表", question_ids=list(q)):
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
