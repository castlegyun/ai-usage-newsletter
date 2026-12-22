"""LINUX DO에서 고른 글의 본문을 브라우저로 받아 저장한다(선택 기능).

LINUX DO는 프로그램 요청에 사람 확인 화면을 띄운다. 그 화면을 넘기려 하지 않고, 사람이 쓰는 크롬에서 고른 글만 연다.
  1) python linuxdo_bodies.py          예선을 통과했지만 본문이 없는 글 번호와, 화면에서 돌릴 코드를 보여 준다
  2) 크롬의 linux.do 탭에서 그 코드를 돌린다 (Claude Code의 크롬 도구, 한 번에 8개까지)
  3) python linuxdo_bodies.py --save    Claude Code 대화 기록에서 결과를 꺼내 data/linuxdo-bodies.json 에 저장한다
예약으로 돌리지 않는다. 받은 본문은 요약의 근거로만 쓰고 저장소에 올리지 않는다.
"""
import json, os, re, sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "linuxdo-bodies.json"
JS = """const ids=__IDS__,o={};for(const id of ids){const r=await fetch('/t/'+id+'.json');if(r.ok){const d=await r.json();if(d.id===id){
const x=new DOMParser().parseFromString(d.post_stream.posts[0].cooked,'text/html');x.querySelectorAll('p,li,br,h1,h2,h3,pre,div').forEach(e=>e.append('\\n'));
o[id]=x.body.textContent.replace(/[ \\t]+/g,' ').replace(/\\s*\\n\\s*/g,'\\n').trim().slice(0,3500);}}await new Promise(r=>setTimeout(r,900));}
const s='LDB1|'+JSON.stringify(o)+'|LDB1END|'+Object.keys(o).length,out=[];for(let i=0;i<s.length;i+=900)out.push(s.slice(i,i+900));out"""


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, (list, dict)):
        for w in (v.values() if isinstance(v, dict) else v):
            yield from strings(w)


def from_log(log):
    """대화 기록의 크롬 도구 결과에서 {글 번호: 본문}을 모은다. 끝 표시와 개수가 맞는 것만 쓴다."""
    calls, got = set(), {}
    for line in open(log, encoding="utf-8"):
        if "LDB1" not in line:
            continue
        for c in (json.loads(line).get("message") or {}).get("content") or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use" and "claude-in-chrome" in c.get("name", ""):
                calls.add(c["id"])
            elif c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
                for t in strings(c.get("content")):
                    try:
                        whole = "".join(strings(json.JSONDecoder().raw_decode(t.lstrip())[0]))
                        m = re.fullmatch(r"LDB1\|(.*)\|LDB1END\|(\d+)", whole, re.S)
                        part = json.loads(m[1]) if m else {}
                    except ValueError:
                        continue
                    if m and len(part) == int(m[2]):
                        got |= part
    return got


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if "--save" in sys.argv:
        sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        log = next((Path.home() / ".claude" / "projects").glob(f"*/{sid}.jsonl"), None) if re.fullmatch(r"[\w-]{8,}", sid) else None
        got = from_log(log) if log else {}
        if not got:
            sys.exit("이 대화에서 받은 본문을 찾지 못함")
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(json.dumps(old | got, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"본문 {len(got)}개 저장:", ", ".join(f"{k}({len(v)}자)" for k, v in got.items()))
        return
    import editor, sources
    items = [x for x in sources.linuxdo() if not x["drop"]]
    seen = editor.screen(items)
    need = [int(x["id"][3:]) for x in items if seen[x["id"]][0] and x["id"][3:] not in old]
    print(f"본문이 필요한 글 {len(need)}개")
    for i in range(0, len(need), 8):
        print("\n" + JS.replace("__IDS__", json.dumps(need[i:i + 8])))


if __name__ == "__main__":
    main()
