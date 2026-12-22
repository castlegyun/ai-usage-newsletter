"""① 자료 수집. 다섯 곳에서 글 목록을 모으고, 고른 글만 본문을 연다.

글 한 건의 모양은 어디서 왔든 같다:
  id, site, title, url, date(YYYY-MM-DD 또는 ""), reaction(사이트에 보이는 반응), rel(같은 목록 가운데 값의 몇 배), body, drop
한 곳이 실패해도 나머지는 계속 모으고, 실패한 곳과 이유를 돌려준다.
사람 확인 화면이 나오면 넘기려 하지 않고 실패로 적는다.
"""
import html, json, os, re, statistics, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (ai-usage-newsletter; student project)"}
CHALLENGE = re.compile(r"<title>\s*(Just a moment|Attention Required|请稍候)|cf-chl|Enable JavaScript and cookies to continue", re.I)
BODY_MAX = 6000          # 본문은 앞에서 이만큼만 근거로 쓴다
EXPERTS = "poteto AndrewYNg karpathy simonw bcherny mattpocockuk swyx garrytan".split()
X_DAYS = 14              # X의 일반 글은 최근 것만 본다
DC = "https://gall.dcinside.com/mgallery/board"

# 읽을거리가 아닌 것: 경품, 계정 나눔, 중계소 광고, 연애, 공지
DROP_TAG = {"抽奖", "公益推广", "福利羊毛", "公益站", "高级推广", "中转站", "情感", "婚姻", "恋爱", "NSFW", "影视", "公告", "订阅节点", "单身", "感情"}
DROP_TITLE = re.compile(r"抽奖|抽个|公益站|邀请码|兑换码|送.{0,6}(额度|\$|刀)|注册送|福利|羊毛|号池|车位|拼车|机场|优惠码")


class Fail(Exception):
    """사람이 읽을 수 있는 실패 이유."""


def get(url, timeout=15):
    try:
        r = requests.get(url, headers=UA, timeout=timeout)
    except requests.RequestException as e:
        raise Fail(f"연결 안 됨({type(e).__name__})")
    if CHALLENGE.search(r.text[:8000]):
        raise Fail(f"사람 확인 화면({r.status_code})")
    if r.status_code != 200:
        raise Fail(f"HTTP {r.status_code}")
    return r


def item(**k):
    return {"date": "", "reaction": 0, "rel": 0.0, "body": "", "drop": "", **k}


def squeeze(t):
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\xa0]+", " ", html.unescape(t or ""))).strip()


# ── 목록 ────────────────────────────────────────────────
def linuxdo():
    """브라우저로 받아 둔 목록 파일을 읽는다. 프로그램 요청은 사람 확인 화면에서 막히므로 직접 요청하지 않는다."""
    folder = os.environ.get("LINUXDO_LIST_DIR") or ROOT / "data" / "linuxdo"
    files = sorted(Path(folder).glob("20*.json"))
    if not files:
        raise Fail("브라우저로 받아 둔 목록 파일이 없음")
    age = (datetime.now(KST).date() - date.fromisoformat(files[-1].stem)).days
    if age > 1:
        raise Fail(f"목록 파일이 {age}일 전 것")
    f = ROOT / "data" / "linuxdo-bodies.json"
    bodies = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return [item(id=f"ld:{r['id']}", site="LINUX DO", title=r["title"], url=f"https://linux.do/t/topic/{r['id']}", date=r["date"],
                 reaction=r["likes"], body=bodies.get(str(r["id"]), "")[:BODY_MAX],
                 drop="경품·판매·잡담 태그" if set(r["tags"]) & DROP_TAG else "")
            for r in json.loads(files[-1].read_text(encoding="utf-8"))["rows"]]


def v2ex():
    """공식 API. 만든 것 공유 게시판과 Claude 게시판."""
    out = []
    for node in ("create", "claude"):
        for t in get(f"https://www.v2ex.com/api/topics/show.json?node_name={node}").json():
            out.append(item(id=f"v2:{t['id']}", site="V2EX", title=t["title"], url=f"https://www.v2ex.com/t/{t['id']}",
                            date=datetime.fromtimestamp(t["created"], KST).date().isoformat(), reaction=t["replies"], body=squeeze(t.get("content"))[:BODY_MAX]))
    return out


def nodeseek():
    """추천글(精品贴) 목록."""
    out = []
    for c in BeautifulSoup(get("https://www.nodeseek.com/award").text, "html.parser").select(".post-list-item"):
        a = c.select_one(".post-title a")
        m = a and re.search(r"/post-(\d+)-1", a.get("href", ""))
        if m:
            n = c.select_one(".info-comments-count")
            n = re.search(r"\d+", n.get("title", "")) if n else None
            out.append(item(id=f"ns:{m[1]}", site="NodeSeek", title=a.get_text(strip=True), url=f"https://www.nodeseek.com/post-{m[1]}-1", reaction=int(n[0]) if n else 0))
    return out


def dcgallery():
    """AI 활용 갤러리의 추천글 목록."""
    out = []
    for r in BeautifulSoup(get(f"{DC}/lists/?id=ai_utilize&exception_mode=recommend").text, "html.parser").select("tr.ub-content[data-no]"):
        a, d, n = r.select_one(".gall_tit a"), r.select_one(".gall_date"), r.select_one(".gall_recommend")
        if a and d and d.get("title") and r.get("data-type") != "icon_notice":
            out.append(item(id=f"dc:{r['data-no']}", site="AI활용 갤러리", title=a.get_text(" ", strip=True), url=f"{DC}/view/?id=ai_utilize&no={r['data-no']}",
                            date=d["title"][:10], reaction=int(re.sub(r"\D", "", n.get_text()) or 0) if n else 0))
    return out


def article_text(a):
    """X 긴 글의 본문. 코드 상자는 따로 달린 자료(entity)에 있어 같이 꺼낸다."""
    c, out = a.get("content") or {}, []
    em = c.get("entityMap") or {}
    em = {str(e.get("key", k)): e.get("value", e) for k, e in enumerate(em)} if isinstance(em, list) else em
    for b in c.get("blocks") or []:
        md = [((em.get(str(r.get("key"))) or {}).get("data") or {}).get("markdown") for r in b.get("entityRanges") or []] if b.get("type") == "atomic" else []
        out += [m for m in md if m] or [b.get("text", "")]
    return "\n".join(x for x in out if x.strip())


def x_posts(user, kind):
    """받아 둔 목록이 있으면 그것을 읽고(고치지 않는다), 없으면 공개 읽기 API를 한 번 부른다."""
    folder = os.environ.get("X_CACHE_DIR")
    f = Path(folder) / f"{user.lower()}-{kind}.json" if folder else None
    if f and f.exists() and time.time() - f.stat().st_mtime < 3 * 86400:
        return json.loads(f.read_text(encoding="utf-8"))
    return get(f"https://api.fxtwitter.com/2/profile/{user}/{kind}").json().get("results") or []


def x_experts():
    out, bad, since = {}, [], datetime.now(timezone.utc) - timedelta(days=X_DAYS)

    def read(job):
        try:
            return *job, x_posts(*job)
        except (Fail, ValueError):
            return *job, None
    with ThreadPoolExecutor(4) as ex:
        lists = list(ex.map(read, [(u, kind) for u in EXPERTS for kind in ("statuses", "articles")]))
    for u, kind, posts in lists:
        if posts is None:
            bad.append(f"@{u} {kind}")
            continue
        for p in posts:
            d, art = parsedate_to_datetime(p["created_at"]), p.get("article") or {}
            if p.get("replying_to") or (d < since and kind == "statuses"):
                continue
            text = squeeze(p.get("text"))
            who = (p.get("author") or {}).get("screen_name", u)
            body = article_text(art) or text
            out[p["id"]] = item(id=f"x:{p['id']}", site="X", title=f"@{who}: {(art.get('title') or text)[:140]}", url=p["url"],
                                date=d.astimezone(KST).date().isoformat(), reaction=p.get("bookmarks") or 0, body=body[:BODY_MAX])
    if not out:
        raise Fail("8명 모두 목록이 안 열림")
    return list(out.values()), bad


SOURCES = {"LINUX DO": linuxdo, "V2EX": v2ex, "NodeSeek": nodeseek, "AI활용 갤러리": dcgallery, "X": x_experts}


def collect_all():
    """(글 목록, {소스: 건수 또는 실패 이유})를 돌려준다."""
    items, status = [], {}
    with ThreadPoolExecutor() as ex:
        jobs = {n: ex.submit(f) for n, f in SOURCES.items()}
    for n, j in jobs.items():
        try:
            got = j.result()
            got, bad = got if isinstance(got, tuple) else (got, [])
            if not got:
                raise Fail("빈 목록(화면 구조가 바뀌었을 수 있음)")
            mid = max(1, statistics.median(x["reaction"] for x in got))
            for x in got:
                x["rel"] = round(x["reaction"] / mid, 1)
                x["drop"] = x["drop"] or ("경품·판매 제목" if DROP_TITLE.search(x["title"]) else "")
            items += got
            status[n] = f"{len(got)}건" + (f" (일부 못 읽음: {', '.join(bad)})" if bad else "")
        except Exception as e:      # 한 곳의 고장이 전체를 멈추지 않게 한다. 이유는 반드시 남긴다
            status[n] = f"실패: {e if isinstance(e, Fail) else type(e).__name__}"
    return list({x["id"]: x for x in items}.values()), status


# ── 본문 ────────────────────────────────────────────────
def open_body(x):
    """본문과 날짜를 채운 새 글을 돌려준다. 못 열면 Fail."""
    if x["site"] == "NodeSeek":
        s = BeautifulSoup(get(x["url"]).text, "html.parser")
        b, t = s.select_one(".post-content"), s.select_one("time[datetime]")
        x = {**x, "body": squeeze(b.get_text("\n"))[:BODY_MAX] if b else "", "date": t["datetime"][:10] if t else ""}
    elif x["site"] == "AI활용 갤러리":
        b = BeautifulSoup(get(x["url"]).text, "html.parser").select_one(".write_div")
        x = {**x, "body": squeeze(b.get_text("\n"))[:BODY_MAX] if b else ""}
    elif x["site"] == "X" and len(x["body"]) < 200:      # 긴 글은 목록에 제목만 있고, 글 하나를 열어야 본문이 나온다
        t = get(f"https://api.fxtwitter.com/status/{x['id'][2:]}").json().get("tweet") or {}
        x = {**x, "body": (article_text(t.get("article") or {}) or squeeze(t.get("text")))[:BODY_MAX]}
    elif x["site"] == "LINUX DO" and not x["body"]:
        raise Fail("본문을 브라우저로 아직 받지 않음")
    if len(x["body"]) < 200:
        raise Fail(f"본문이 {len(x['body'])}자뿐(그림이나 링크만 있는 글)")
    return x
