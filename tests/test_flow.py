"""키 없이 흐름만 확인하는 시험. 언어 모델의 답은 흉내 낸 것이고, 제출 결과에는 쓰지 않는다.
실행: python tests/test_flow.py"""
import os, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import editor, newsletter as n, sources

BODY = "저는 Claude Code 2.1.354에서 작업 전에 성공 조건 세 줄을 먼저 적었습니다. 그러자 다시 고친 횟수가 9번에서 3번으로 줄었습니다. 명령은 /plan 입니다. " * 4
GOOD = dict(quotes=["작업 전에 성공 조건 세 줄을 먼저 적었습니다"], headline="성공 조건 세 줄 먼저 적기", summary="글쓴이는 다시 고친 횟수가 9번에서 3번으로 줄었다고 합니다.", why="다시 시키는 일이 줄 수 있습니다.", try_it="다음 작업 전에 성공 조건을 세 줄 적어 봅니다.")
X = lambda i, **k: sources.item(id=f"t:{i}", site="X", title=f"글 {i}", url=f"https://example.com/{i}", date="2099-01-01", body=BODY, **k)
done, shift = 0, [0]


def ok(name, cond):
    global done
    assert cond, name
    done += 1
    print("통과", name)


def play(items, judge, write=None, score=(3, 3, 2)):
    """judge(제목, 몇 번째 검수인가) → 문제 목록 또는 None(검수 모델 고장)"""
    seen, wrote = {}, []

    def ask(system, user, shape, role):
        title = user.split("\n")[1] if user.startswith("[제목]") else ""
        if shape is editor.Glances:
            lines = [l.split(". ", 1)[1].rsplit(" | ", 1)[0] for l in user.splitlines()]
            return editor.Glances(rows=[editor.Glance(index=i, title_head=lines[(i + shift[0]) % len(lines)], open=True, reason="해 본 기록") for i in range(len(lines))])
        if shape is editor.Score:
            return editor.Score(evidence_quote="명령은 /plan 입니다", grounded=score[0], usable=score[1], fresh=score[2], discard="", reason="방법과 숫자가 있음", topic=title)
        if shape is editor.Draft:
            wrote.append(title)
            return (write or (lambda t: editor.Draft(**GOOD)))(title)
        seen[title] = seen.get(title, 0) + 1
        p = judge(title, seen[title])
        return None if p is None else editor.Verdict(problems=p, ok=not p)
    editor.ask, sources.collect_all = ask, lambda: (items, {"X": f"{len(items)}건", "V2EX": "실패: HTTP 403"})
    n.print = lambda *a, **k: None
    with tempfile.TemporaryDirectory() as d:
        n.SENT, editor.SCREENED = Path(d) / "sent.json", Path(d) / "screened.json"
        s = n.run(Path(d) / "run")
        s["files"] = sorted(p.name for p in (Path(d) / "run").iterdir())
        s["remember"] = n.SENT.exists()
    s["wrote"] = wrote
    return s


os.environ["DRY_RUN"] = "1"
s = play([X(i) for i in range(9)], lambda t, k: [])
ok("다섯 건 발행, 대기 세 건, 한 건은 자리가 참", len(s["verified"]) == 5 and len(s["reserve"]) == 3 and sum(r["reason"] == "자리가 참" for r in s["table"]) == 1)
ok("모든 글에 단계와 이유가 있음", all(r["stage"] and r["reason"] for r in s["table"]) and len(s["table"]) == 9)
ok("시험 실행이면 보낸 글로 기록하지 않음", not s["remember"] and s["files"] == ["checks.json", "log.txt", "selection.csv"])

s = play([X(i) for i in range(5)], lambda t, k: ["지어낸 숫자"] if t == "글 1" and k == 1 else [])
ok("한 번 떨어진 글은 다시 써서 통과", len(s["verified"]) == 5 and s["wrote"].count("글 1") == 2)

s = play([X(i) for i in range(6)], lambda t, k: ["지어낸 숫자"] if t == "글 1" else [])
ok("두 번 떨어지면 건너뛰고 대기 후보로 채움", {a["title"] for a in s["verified"]} == {"글 0", "글 2", "글 3", "글 4", "글 5"} and s["wrote"].count("글 1") == 2)

s = play([X(i) for i in range(9)], lambda t, k: ["지어낸 숫자"])
ok("모두 떨어져도 끝까지 가서 빈 소식 카드", s["verified"] == [] and s["sent"] and len(s["wrote"]) == 16)

s = play([X(0)], lambda t, k: None)
ok("검수 모델이 고장 나면 합격으로 치지 않음", s["verified"] == [])

s = play([X(0), X(1)], lambda t, k: [], write=lambda t: None if t == "글 0" else editor.Draft(**GOOD))
ok("한 글을 못 써도 나머지는 발행", [a["title"] for a in s["verified"]] == ["글 1"])

s = play([X(0)], lambda t, k: [], score=(2, 2, 1))
ok("6점 미만은 탈락하고 점수가 남음", s["verified"] == [] and s["table"][0]["total"] == 5)

shift[0] = 1
s = play([X(i) for i in range(5)], lambda t, k: [])
shift[0] = 0
ok("번호를 밀려 적은 답은 쓰지 않음", s["verified"] == [] and all("번호를 틀림" in r["reason"] for r in s["table"]))

shift[0] = 1
s = play([{**X(i), "title": f"@same: {w} 이야기"} for i, w in enumerate(("사과", "바다", "구름"))], lambda t, k: [])
shift[0] = 0
ok("같은 사람의 X 글끼리 번호가 밀려도 잡음", all("번호를 틀림" in r["reason"] for r in s["table"]))

s = play([], lambda t, k: [])
ok("모은 글이 없어도 멈추지 않음", s["sent"].startswith("시험"))

ok("맞는 요약은 코드 검사 통과", editor.code_check(GOOD, X(0)) == [])
ok("이름 뒤에 붙은 조사는 문제로 보지 않음", editor.code_check({**GOOD, "summary": "글쓴이는 Claude Code 2.1.354에서 적었고, 2.1.354를 썼다고 합니다."}, X(0)) == [])
for name, change in {"없는 근거 구절": dict(quotes=["이 방법으로 매출이 두 배가 되었습니다"]), "없는 버전": dict(summary="Claude Code 2.1.399에서 확인했습니다."),
                     "없는 모델 이름": dict(summary="GPT-6에서 시험했습니다."), "없는 명령": dict(try_it="`/ultra`를 실행합니다."), "번역 안 된 중국어": dict(summary="글쓴이는 开发调优 게시판에 적었습니다."), "영어로 쓴 요약": dict(summary="It works well.")}.items():
    ok(f"일부러 틀린 요약을 잡음: {name}", editor.code_check({**GOOD, **change}, X(0)))

os.environ.update(DRY_RUN="0", TELEGRAM_BOT_TOKEN="SECRET", TELEGRAM_CHAT_ID="1")
real, calls = n.requests.post, []


def post(fail_at):
    def f(url, json, timeout):
        calls.append(json["text"])
        if len(calls) == fail_at:
            raise n.requests.ConnectionError(f"failed: {url}")
        return type("R", (), {"status_code": 200})
    calls.clear()
    return f


n.requests.post = post(1)
s = play([X(0)], lambda t, k: [])
ok("전송이 실패해도 멈추지 않고, 봇 토큰이 기록에 없음", "전송 실패" in s["sent"] and "SECRET" not in str(s["log"]) and not s["remember"])
n.requests.post = post(0)
s = play([X(0)], lambda t, k: [])
ok("보낸 글은 기억함", s["sent"] == "보냄" and s["remember"])
long = lambda t: editor.Draft(**{**GOOD, "headline": "제목 a < b & c " * 12, "summary": "글쓴이는 조건을 적었다고 합니다. " * 60, "why": "의미 " * 200, "try_it": "해 보기 " * 100})
n.requests.post = post(2)
s = play([X(i) for i in range(5)], lambda t, k: [], write=long)
ok("길면 4096자 안에서 나누고, 특수 문자를 바꾸고, 끊기면 나간 만큼만 적음", all(len(c) <= 4096 for c in calls) and "a &lt; b &amp; c" in calls[0] and "1/" in s["sent"] and s["remember"])
n.requests.post = real
print(f"\n{done}개 모두 통과")
