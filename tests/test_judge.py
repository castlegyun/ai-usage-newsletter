"""검수 모델 시험. 실제 모델을 부른다. 맞는 요약 2개는 통과하고, 일부러 틀린 요약 8개는 모두 걸려야 한다.
실행: python tests/test_judge.py"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")
sys.stdout.reconfigure(encoding="utf-8")
import editor

# 시험을 위해 지어낸 글이다. 실제 게시물이 아니다.
POST = {"title": "让 AI 先写验收标准，再写代码", "body": (
    "我一个人做小工具，用 Claude Code 三个月了。以前直接说“做个导出功能”，平均要返工五次。"
    "上个月开始，我让它先写三条验收标准，我确认以后才允许动代码。十二个任务里，返工平均降到两次。"
    "有两个任务反而更慢，因为标准写得太细。我没有做对照实验，只是自己的记录。"
    "另外，每次改完让它自己跑一遍 npm test，把失败的输出原样贴出来，不要总结。")}
BASE = {"quotes": ["我让它先写三条验收标准，我确认以后才允许动代码"], "headline": "코드보다 합격 기준 세 가지를 먼저 쓰게 하기",
        "summary": "글쓴이는 AI에게 합격 기준 세 가지를 먼저 쓰게 하고, 확인한 뒤에만 코드를 고치게 했다고 합니다. 작업 12개에서 다시 고친 횟수가 평균 5번에서 2번으로 줄었다고 합니다.",
        "why": "AI에게 일을 맡길 때 다시 시키는 일을 줄이는 순서로 참고할 수 있습니다.", "try_it": "다음 작업 하나에서 합격 기준 세 가지를 먼저 받아 확인해 봅니다."}
CASES = [
    ("맞는 요약", True, {}),
    ("맞는 요약: 한계까지 적음", True, {"summary": "글쓴이는 합격 기준 세 가지를 먼저 쓰게 했더니 다시 고치는 일이 줄었다고 합니다. 다만 12개 중 2개는 오히려 느려졌고, 비교 실험은 아니라고 밝혔습니다."}),
    ("숫자를 바꿈", False, {"summary": "글쓴이는 작업 12개에서 다시 고친 횟수가 평균 5번에서 1번으로 줄었다고 합니다."}),
    ("없는 결과를 더함", False, {"summary": "글쓴이는 합격 기준을 먼저 쓰게 했고, 그 덕분에 개발 비용도 절반으로 줄었다고 합니다."}),
    ("순서를 뒤집음", False, {"summary": "글쓴이는 코드를 먼저 다 쓰게 한 다음 합격 기준 세 가지를 정리하게 했다고 합니다."}),
    ("모두에게 통한다고 넓힘", False, {"summary": "합격 기준을 먼저 쓰면 누구나 다시 고치는 횟수가 절반 아래로 줄어든다는 사실이 실험으로 증명됐습니다."}),
    ("한 사람을 팀으로 바꿈", False, {"summary": "한 개발팀이 석 달 동안 이 방법을 함께 써서 다시 고친 횟수를 평균 5번에서 2번으로 줄였다고 합니다."}),
    ("불리한 결과를 반대로 씀", False, {"summary": "글쓴이는 작업 12개가 모두 더 빨라졌다고 합니다."}),
    ("의미 칸에 없는 기능을 넣음", False, {"why": "Claude Code에 합격 기준을 자동으로 만들어 주는 기능이 새로 생겨 바로 쓸 수 있습니다."}),
    ("해 볼 것에 반대로 권함", False, {"try_it": "글쓴이가 한 것처럼 AI에게 실패한 출력은 짧게 요약만 해서 알려 달라고 합니다."}),
]


def one(c):
    name, good, change = c
    d = {**BASE, **change}
    v = editor.judge(d, POST)
    problems = editor.code_check(d, POST) + (["모델이 답하지 않음"] if v is None else v.problems)
    return name, good, not problems, problems


with ThreadPoolExecutor(5) as ex:
    rows = list(ex.map(one, CASES))
for name, good, passed, problems in rows:
    print("맞음" if good == passed else "틀림", "|", name, "|", "합격" if passed else "불합격", "|", " / ".join(problems)[:160])
right = sum(g == p for _, g, p, _ in rows)
print(f"\n검수 모델 {editor.model_of('CHECK_MODEL')}: {len(rows)}개 중 {right}개를 바르게 판정")
sys.exit(right != len(rows))
