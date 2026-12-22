"""AI 활용 뉴스레터 에이전트: 수집 → 선별 → 요약 → 검수 → 발행.

실행: python newsletter.py            (DRY_RUN=0 일 때만 Discord로 보낸다)
기록: runs/<시각>/ 에 고른 이유, 탈락 이유, 검수 결과, 발행한 글이 남는다.
"""
import csv, json, operator, os, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, TypedDict

import requests
from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

import editor
import sources

ROOT = Path(__file__).resolve().parent
SENT = ROOT / "data" / "sent.json"      # 이미 보낸 글. 다시 보내지 않는다
TARGET = 5                              # 한 번에 보낼 글
RESERVE = 3                             # 검수에서 떨어지면 채울 후보
MAX_OPEN = 40                           # 본문을 열어 볼 글의 상한 (사이트 부담과 비용)
MAX_OLD = 2                             # 30일 넘은 글은 두 건까지
FIELDS = ["id", "site", "title", "url", "date", "reaction", "rel", "stage", "grounded", "usable", "fresh", "total", "reason"]


class Brief(TypedDict):
    collected: list                             # ① 모은 글
    status: dict                                # ① 소스별 건수 또는 실패 이유
    table: list                                 # ② 모든 글의 점수와 탈락 이유
    reserve: list                               # ② 대기 후보
    todo: list                                  # ③ 이번에 쓸 글 (다시 쓰기 포함)
    round: int
    drafted: Annotated[list, operator.add]      # ③ 동시에 쓴 초안이 모인다
    verified: list                              # ④ 통과한 글
    checks: Annotated[list, operator.add]       # ④ 검수 기록
    sent: str                                   # ⑤ 발행 결과
    log: Annotated[list, operator.add]


INIT = {"collected": [], "status": {}, "table": [], "reserve": [], "todo": [], "round": 0, "drafted": [], "verified": [], "checks": [], "sent": "", "log": []}


def collect(s):
    items, status = sources.collect_all()
    return {"collected": items, "status": status, "log": [f"① 수집   {len(items)}건 · " + " · ".join(f"{k} {v}" for k, v in status.items())]}


def is_old(x):
    return bool(x["date"]) and x["date"] < (datetime.now(sources.KST) - timedelta(days=30)).date().isoformat()


def select(s):
    sent = json.loads(SENT.read_text(encoding="utf-8")) if SENT.exists() else {}
    rows = {x["id"]: {**{k: x.get(k, "") for k in FIELDS}, "stage": "", "reason": ""} for x in s["collected"]}

    def out(x, stage, reason, **k):
        rows[x["id"]].update(stage=stage, reason=reason, **k)

    # 1) 규칙: 이미 보낸 글, 경품·판매 글
    live = []
    for x in s["collected"]:
        why = "이미 보낸 글" if x["id"] in sent else x["drop"]
        out(x, "규칙에서 탈락", why) if why else live.append(x)

    # 2) 예선: 제목을 묶음으로 보고 열어 볼 글을 정한다
    seen = editor.screen(live)
    passed = []
    for x in live:
        ok, why = seen[x["id"]]
        out(x, "예선 통과" if ok else "예선 탈락", why)
        if ok:
            passed.append(x)
    # 상한을 넘으면 소스를 번갈아 가며 남긴다. 한 곳이 자리를 다 차지하지 않게 한다
    by = {}
    for x in passed:
        by.setdefault(x["site"], []).append(x)
    order = [x for k in range(len(passed)) for L in by.values() if k < len(L) for x in [L[k]]]
    for x in order[MAX_OPEN:]:
        out(x, "예선 통과, 안 엶", f"본문 열기 상한 {MAX_OPEN}건을 넘음")

    # 3) 본선: 본문을 열고 한 건씩 점수를 매긴다
    def final(x):
        try:
            y = sources.open_body(x)
        except Exception as e:
            return x, None, str(e) if isinstance(e, sources.Fail) else type(e).__name__
        return y, editor.grade(y), ""
    good = []
    with ThreadPoolExecutor(4) as ex:
        for x, g, err in ex.map(final, order[:MAX_OPEN]):
            rows[x["id"]]["date"] = x["date"]
            if g is None:
                out(x, "본선 탈락", err or "점수 모델이 답하지 않음")
                continue
            total = g.grounded + g.usable + g.fresh
            real = editor.flat(g.evidence_quote) and editor.flat(g.evidence_quote) in editor.flat(x["body"])
            why = g.discard and f"버리는 글: {g.discard}" or (not real and "점수의 근거 구절이 본문에 없음") or (total < editor.PASS_SCORE and f"{total}점 (기준 {editor.PASS_SCORE}점): {g.reason}")
            out(x, "본선 탈락" if why else "본선 통과", why or g.reason, grounded=g.grounded, usable=g.usable, fresh=g.fresh, total=total)
            if not why:
                good.append({**x, "total": total, "topic": g.topic, "old": is_old(x)})

    # 4) 점수 순으로 고른다. 같은 주제는 하나만, 오래된 글은 두 건까지
    good.sort(key=lambda x: (-x["total"], x["old"]))
    keep, topics, old = [], set(), 0
    for x in good:
        t = editor.flat(x["topic"])
        if t in topics:
            out(x, "본선 통과, 뺌", f"같은 주제가 이미 있음: {x['topic']}")
        elif x["old"] and old >= MAX_OLD:
            out(x, "본선 통과, 뺌", f"오래된 글은 {MAX_OLD}건까지")
        elif len(keep) >= TARGET + RESERVE:
            out(x, "본선 통과, 뺌", "자리가 참")
        else:
            topics.add(t); old += x["old"]; keep.append(x)
            rows[x["id"]]["stage"] = "선택" if len(keep) <= TARGET else "대기 후보"
    missing = [i for i, r in rows.items() if not r["stage"] or not r["reason"]]
    return {"table": list(rows.values()), "todo": [{"item": x, "tries": 1} for x in keep[:TARGET]], "reserve": keep[TARGET:],
            "log": [f"② 선별   {len(rows)} → 규칙 통과 {len(live)} → 예선 {len(passed)} → 본문 확인 {len(order[:MAX_OPEN])} → {editor.PASS_SCORE}점 이상 {len(good)} → 선택 {len(keep[:TARGET])} · 대기 {len(keep[TARGET:])}"
                    + (f" · 이유가 빠진 글 {len(missing)}건" if missing else " · 모든 글에 이유 기록")]}


def fan_out(s):
    """쓸 글마다 write를 하나씩 동시에 띄운다. 쓸 글이 없으면 발행으로 간다."""
    return [Send("write", {**j, "round": s["round"]}) for j in s["todo"]] or "publish"


def write(j):
    x = j["item"]
    d = editor.write(x, j.get("before"), j.get("problems", ()))
    return {"drafted": [{"item": x, "tries": j["tries"], "round": j["round"], "draft": d.model_dump() if d else None}],
            "log": [f"③ 요약   {'다시 씀' if j['tries'] > 1 else '씀'} · {x['site']} · {d.headline if d else '모델이 답하지 않음'}"]}


def verify(s):
    """떨어지면 한 번 다시 쓰고, 또 떨어지면 건너뛰고 대기 후보로 채운다."""
    now = [d for d in s["drafted"] if d["round"] == s["round"]]
    with ThreadPoolExecutor(5) as ex:
        found = list(ex.map(lambda d: editor.check(d["draft"], d["item"]) if d["draft"] else ["초안을 만들지 못함"], now))
    ok, todo, checks, log, reserve = list(s["verified"]), [], [], [], list(s["reserve"])
    for d, bad in zip(now, found):
        x = d["item"]
        result = "합격" if not bad else "다시 쓰기" if d["tries"] == 1 else "건너뜀"
        checks.append({"id": x["id"], "url": x["url"], "try": d["tries"], "result": result, "problems": bad, "draft": d["draft"]})
        log.append(f"④ 검수   {result} · {d['draft']['headline'] if d['draft'] else x['title'][:40]}" + (f" · {bad}" if bad else ""))
        if not bad:
            ok.append({**x, **d["draft"]})
        elif d["tries"] == 1:
            todo.append({"item": x, "tries": 2, "before": json.dumps(d["draft"], ensure_ascii=False), "problems": bad})
        elif reserve:
            todo.append({"item": reserve.pop(0), "tries": 1})
            log.append(f"         대기 후보로 채움 · {todo[-1]['item']['title'][:40]}")
    return {"verified": ok, "todo": todo, "reserve": reserve, "round": s["round"] + 1, "checks": checks, "log": log}


# ── ⑤ 발행 ──────────────────────────────────────────────
def build_embeds(day, articles, status):
    """Discord 카드. 한도: 카드 10장, 전체 6000자."""
    down = [f"{k} {v}" for k, v in status.items() if v.startswith("실패")]
    foot = {"footer": {"text": ("이번에 못 읽은 곳: " + ", ".join(down))[:500]}} if down else {}
    if not articles:
        return [{"title": f"AI 활용 노트 · {day}", "description": "오늘은 기준을 넘은 글이 없습니다. 억지로 채우지 않았습니다.", **foot}]
    embeds = [{"title": f"AI 활용 노트 · {day}", "description": f"**오늘 먼저 볼 것:** {articles[0]['headline']}\n{articles[0]['why']}"[:1000], "color": 0x2F6F5E, **foot}]
    for i, a in enumerate(articles, 1):
        embeds.append({"title": f"{i}. {a['headline']}"[:256], "url": a["url"], "color": 0x8A8F98 if a.get("old") else 0x2F6F5E,
                       "description": f"{a['summary']}\n\n**나에게 의미**\n{a['why']}\n\n**오늘 해 볼 것**\n{a['try_it']}"[:1100],
                       "footer": {"text": f"{a['site']} · {a['date'] or '날짜 모름'}{' · 다시 볼 만한 예전 글' if a.get('old') else ''} · {a['total']}/9점 · 글쓴이의 경험이며 따로 검증하지 않음"}})
    size = lambda: sum(len(e["title"]) + len(e["description"]) + len(e.get("footer", {}).get("text", "")) for e in embeds)
    while len(embeds) > 10 or size() > 5800:
        embeds.pop()
    return embeds


def publish(s):
    day = datetime.now(sources.KST).strftime("%Y-%m-%d")
    articles = sorted(s["verified"], key=lambda a: (-a["total"], a["old"]))[:TARGET]
    embeds = build_embeds(day, articles, s["status"])
    hook = os.environ.get("DISCORD_WEBHOOK_URL")
    if os.environ.get("DRY_RUN", "1") != "0" or not hook:
        print(json.dumps(embeds, ensure_ascii=False, indent=2))
        result = "시험 실행(보내지 않음)"
    else:
        try:        # 오류 문구에는 웹훅 주소가 들어 있으므로 상태 번호만 남긴다
            r = requests.post(hook, json={"username": "AI 활용 노트", "embeds": embeds, "allowed_mentions": {"parse": []}}, timeout=20)
            result = "보냄" if r.status_code in (200, 204) else f"전송 실패(HTTP {r.status_code})"
        except requests.RequestException as e:
            result = f"전송 실패({type(e).__name__})"
    if result == "보냄":
        old = json.loads(SENT.read_text(encoding="utf-8")) if SENT.exists() else {}
        SENT.parent.mkdir(exist_ok=True)
        SENT.write_text(json.dumps(old | {a["id"]: day for a in articles[:len(embeds) - 1]}, ensure_ascii=False, indent=0), encoding="utf-8")
    return {"sent": result, "log": [f"⑤ 발행   {len(articles)}건 · {result}"]}


def build():
    g = StateGraph(Brief)
    for f in (collect, select, write, verify, publish):
        g.add_node(f.__name__, f)
    g.add_edge(START, "collect")
    g.add_edge("collect", "select")
    g.add_conditional_edges("select", fan_out, ["write", "publish"])
    g.add_edge("write", "verify")
    g.add_conditional_edges("verify", fan_out, ["write", "publish"])
    g.add_edge("publish", END)
    return g.compile()


def save(s, folder):
    """실행 기록. 남의 글 본문은 남기지 않고, 근거 구절과 주소만 남긴다."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "selection.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(sorted(s["table"], key=lambda r: -(r["total"] or 0) if r["total"] != "" else 1))
    (folder / "checks.json").write_text(json.dumps(s["checks"], ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "log.txt").write_text("\n".join(s["log"]) + "\n", encoding="utf-8")


def run(folder=None):
    s = build().invoke(INIT, {"recursion_limit": 60})
    save(s, folder or ROOT / "runs" / datetime.now(sources.KST).strftime("%Y-%m-%d_%H%M"))
    return s


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    try:
        final = run()
    except editor.SetupError as e:
        sys.exit(f"[멈춤] {e}")
    print("\n".join(final["log"]))
    sys.exit(1 if final["sent"].startswith("전송 실패") else 0)
