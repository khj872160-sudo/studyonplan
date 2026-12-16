#!/usr/bin/env python3
"""스터디온플랜 카드뉴스 자동 게시 프로그램.

하는 일 (순서대로)
 1. posts.json 에서 아직 안 올린 첫 번째 글을 고른다.
 2. 금지 표현이 있으면 게시하지 않고 멈춘다.
 3. 카드뉴스 이미지(JPEG)를 만든다.
 4. 이미지를 GitHub 저장소에 올려 인터넷 주소로 만든다.
 5. 인스타그램에 캐러셀(여러 장) 게시물로 올린다.
 6. 올린 기록(posted.json)을 저장한다.

실행 방법
  python run.py               실제 게시
  python run.py --no-post     이미지만 만들어 저장소에 올리고, 게시는 하지 않음 (테스트)
  python run.py --render-only 이 컴퓨터에서 이미지만 만들어 봄 (git/인스타 사용 안 함)
"""
import datetime
import html
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
POSTS_FILE = ROOT / "posts.json"
STATE_FILE = ROOT / "posted.json"
IMG_DIR = ROOT / "images"
KST = datetime.timezone(datetime.timedelta(hours=9))
GRAPH = "https://graph.facebook.com"
BRAND = "스터디온플랜"
SERIES = "학점은행제 길잡이"

# 이 단어가 글(캡션·카드 문구)에 들어 있으면 게시하지 않고 멈춥니다.
BANNED = [
    "무조건", "100%", "100퍼센트", "합격 보장", "합격보장", "취득 보장", "보장",
    "최단기", "최저가", "최고", "1위", "전액 환불", "확실히", "완벽", "즉시 인정",
]

CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{width:1080px;height:1350px;font-family:'Noto Sans CJK KR','Noto Sans KR',sans-serif;color:#10213f;background:#f4f8ff;position:relative;overflow:hidden;word-break:keep-all}
.top{position:absolute;top:56px;left:72px;right:72px;display:flex;justify-content:space-between;font-size:28px;font-weight:700;color:#2563eb}
.top span:last-child{color:#8aa0c8;font-weight:500}
.wrap{position:absolute;left:72px;right:72px;top:150px;bottom:150px;display:flex;flex-direction:column;justify-content:center}
.in{width:100%;transform-origin:left center}
h1{font-size:92px;line-height:1.25;font-weight:900;letter-spacing:-2px}
h2{font-size:64px;line-height:1.3;font-weight:900;letter-spacing:-1px;margin-bottom:44px}
h2 em,h1 em{font-style:normal;color:#2563eb}
p.lead{font-size:40px;line-height:1.6;color:#33466b;font-weight:500}
.card{background:#fff;border-radius:36px;padding:38px 46px;margin-bottom:26px;box-shadow:0 8px 28px rgba(37,99,235,.10)}
.card b{color:#2563eb}
.sm{font-size:36px;color:#33466b;line-height:1.5;font-weight:500}
.sm small{display:block;font-size:28px;color:#6b7fa6;margin-top:8px;font-weight:400}
.big{font-size:84px;font-weight:900;color:#2563eb;line-height:1.1}
.big span{font-size:42px}
.row{display:flex;align-items:center;gap:32px}
.num{width:76px;height:76px;border-radius:50%;background:#2563eb;color:#fff;font-size:40px;font-weight:900;display:flex;align-items:center;justify-content:center;flex:none}
.item{font-size:38px;font-weight:700;line-height:1.4}
.item small{display:block;font-size:28px;color:#6b7fa6;font-weight:500;margin-top:4px}
.foot{position:absolute;left:72px;right:72px;bottom:56px;font-size:24px;color:#8aa0c8;display:flex;justify-content:space-between}
.pill{display:inline-block;background:#dbe8ff;color:#2563eb;border-radius:999px;padding:12px 30px;font-size:30px;font-weight:700;margin-bottom:36px}
.cover{background:linear-gradient(160deg,#1d4ed8,#2563eb 55%,#60a5fa);color:#fff}
.cover .top,.cover .top span:last-child,.cover .foot{color:#dbe8ff}
.cover h1 em{color:#fde68a}
.cover .pill{background:rgba(255,255,255,.2);color:#fff}
.cover p.lead{color:#e6efff;margin-top:44px}
.cta{background:linear-gradient(160deg,#1d4ed8,#2563eb);color:#fff}
.cta .top,.cta .top span:last-child,.cta .foot{color:#cfe0ff}
.cta h2{color:#fff}
.btn{background:#fff;color:#1d4ed8;border-radius:36px;padding:44px 48px;font-size:46px;font-weight:900;line-height:1.4;margin-top:48px}
.btn small{display:block;font-size:30px;font-weight:500;color:#4a5f88;margin-top:14px}
"""


# ---------------------------------------------------------------- 문구 처리
def esc(s):
    return html.escape(s, quote=False)


def fmt(s):
    """**굵게**, [[강조색]] 표시를 HTML 로 바꾼다."""
    s = esc(s)
    s = s.replace("&lt;br&gt;", "<br>").replace("&lt;em&gt;", "<em>").replace("&lt;/em&gt;", "</em>")
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"\[\[(.+?)\]\]", r"<em>\1</em>", s)
    return s


def plain(s):
    return re.sub(r"\*\*|\[\[|\]\]|<br>|</?em>", "", s)


def all_text(post):
    parts = [post["caption"], post.get("title", "")]
    for sl in post["slides"]:
        for v in sl.values():
            if isinstance(v, str):
                parts.append(plain(v))
            elif isinstance(v, list):
                for it in v:
                    if isinstance(it, str):
                        parts.append(plain(it))
                    elif isinstance(it, dict):
                        parts.extend(plain(str(x)) for x in it.values())
    return "\n".join(parts)


def check_banned(post):
    text = all_text(post)
    return [w for w in BANNED if w in text]


# ---------------------------------------------------------------- 카드 HTML
def page(inner, cls, n, total, source):
    foot = f'<div class="foot"><span>{esc(source) if cls not in ("cover",) else ""}</span><span>{n} / {total}</span></div>'
    return (
        f'<html><head><meta charset="utf-8"><style>{CSS}</style></head>'
        f'<body class="{cls}"><div class="top"><span>{BRAND}</span><span>{SERIES}</span></div>'
        f'<div class="wrap"><div class="in">{inner}</div></div>{foot}</body></html>'
    )


def build_slide(sl, n, total, source):
    t = sl["type"]
    if t == "cover":
        inner = (
            f'<div class="pill">{esc(sl["tag"])}</div><h1>{fmt(sl["title"])}</h1>'
            f'<p class="lead">{fmt(sl["sub"])}</p>'
        )
        return page(inner, "cover", n, total, source)
    if t == "points":
        cards = "".join(f'<div class="card"><p class="sm">{fmt(x)}</p></div>' for x in sl["items"])
        return page(f'<h2>{fmt(sl["title"])}</h2>{cards}', "", n, total, source)
    if t == "steps":
        rows = ""
        for i, x in enumerate(sl["items"], 1):
            main, _, sub = x.partition("|")
            subh = f"<small>{fmt(sub)}</small>" if sub else ""
            rows += (
                f'<div class="card" style="padding:22px 38px;margin-bottom:18px"><div class="row">'
                f'<div class="num">{i}</div><div class="item">{fmt(main)}{subh}</div></div></div>'
            )
        return page(f'<h2>{fmt(sl["title"])}</h2>{rows}', "", n, total, source)
    if t == "stats":
        cards = ""
        for r in sl["rows"]:
            sub = f'<p class="sm" style="margin-top:10px">{fmt(r["sub"])}</p>' if r.get("sub") else ""
            cards += (
                f'<div class="card"><p class="sm">{fmt(r["label"])}</p>'
                f'<div class="big">{esc(r["big"])}<span>{esc(r.get("unit", ""))}</span></div>{sub}</div>'
            )
        return page(f'<h2>{fmt(sl["title"])}</h2>{cards}', "", n, total, source)
    if t == "note":
        body = "".join(f'<div class="card"><p class="sm">{fmt(x)}</p></div>' for x in sl["body"])
        return page(f'<h2>{fmt(sl["title"])}</h2>{body}', "", n, total, source)
    if t == "cta":
        inner = (
            '<h2>내 학점,<br>얼마나 인정될까?</h2>'
            '<p class="lead" style="color:#dbe8ff">나에게 맞는 학위 계획이 궁금하다면<br>편하게 문의해 주세요</p>'
            '<div class="btn">무료 학점 진단<small>프로필 링크에서 상담 신청 ▶</small></div>'
        )
        return page(inner, "cta", n, total, source)
    raise ValueError(f"알 수 없는 카드 종류: {t}")


FIT_JS = """() => {
  const w = document.querySelector('.wrap'), c = document.querySelector('.in');
  const avail = w.clientHeight, h = c.offsetHeight;
  if (h > avail) { const s = avail / h; c.style.transform = 'scale(' + s + ')'; return s; }
  return 1;
}"""


def render_images(post, out_dir):
    from PIL import Image
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    slides = list(post["slides"]) + [{"type": "cta"}]
    total = len(slides)
    source = post.get("source", "출처: 국가평생교육진흥원 학점은행제")
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        pg = browser.new_page(viewport={"width": 1080, "height": 1350})
        for i, sl in enumerate(slides, 1):
            pg.set_content(build_slide(sl, i, total, source))
            pg.wait_for_timeout(150)
            scale = pg.evaluate(FIT_JS)
            if scale < 0.8:
                print(f"  ! {i}번 카드는 글이 많아 {scale:.2f}배로 줄였어요.")
            png = pg.screenshot()
            img = Image.open(io.BytesIO(png)).convert("RGB")
            path = out_dir / f"{i:02d}.jpg"
            img.save(path, "JPEG", quality=92)
            paths.append(path)
        browser.close()
    return paths


# ---------------------------------------------------------------- 기록/선택
def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def pick_next(posts, state):
    done = {p["id"] for p in state["posted"]}
    for p in posts:
        if p["id"] not in done:
            return p
    return None


# ---------------------------------------------------------------- git
def git(*args):
    subprocess.run(
        ["git", "-c", "user.name=studyonplan-bot", "-c", "user.email=bot@users.noreply.github.com", *args],
        check=True,
    )


def commit_push(message):
    git("add", "-A")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
        git("commit", "-m", message)
        git("push")


# ---------------------------------------------------------------- 인스타그램
def api(method, path, params):
    url = f"{GRAPH}/{path}"
    data = urllib.parse.urlencode(params)
    if method == "GET":
        req = urllib.request.Request(f"{url}?{data}")
    else:
        req = urllib.request.Request(url, data=data.encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise RuntimeError(f"인스타그램 API 오류 {e.code}: {body}") from None


def wait_url(url, timeout=150):
    """이미지 주소가 인터넷에서 열릴 때까지 기다린다."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "studyonplan-bot"})
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 200 and r.headers.get("Content-Type", "").startswith("image/"):
                    return
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError(f"이미지 주소가 열리지 않아요: {url}")


def publish_carousel(ig_id, token, urls, caption):
    children = []
    for u in urls:
        wait_url(u)
        r = api("POST", f"{ig_id}/media", {"image_url": u, "is_carousel_item": "true", "access_token": token})
        children.append(r["id"])
    r = api(
        "POST",
        f"{ig_id}/media",
        {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption, "access_token": token},
    )
    container = r["id"]
    for _ in range(30):  # 최대 5분
        st = api("GET", container, {"fields": "status_code", "access_token": token}).get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"게시 준비 실패: {st}")
        time.sleep(10)
    else:
        raise RuntimeError("게시 준비가 5분 안에 끝나지 않았어요.")
    return api("POST", f"{ig_id}/media_publish", {"creation_id": container, "access_token": token})["id"]


# ---------------------------------------------------------------- 메인
def main(argv):
    render_only = "--render-only" in argv
    no_post = "--no-post" in argv
    posts = load_json(POSTS_FILE, [])
    state = load_json(STATE_FILE, {"posted": []})
    today = datetime.datetime.now(KST).date().isoformat()

    if not (render_only or no_post) and not os.environ.get("FORCE"):
        if any(p.get("date") == today for p in state["posted"]):
            print(f"오늘({today})은 이미 게시했어요. 건너뜁니다.")
            return 0

    post = pick_next(posts, state)
    if post is None:
        print("올릴 글이 더 없어요. posts.json 에 새 글을 추가해 주세요.")
        return 1
    print(f"오늘의 글: {post['id']} - {post.get('title', '')}")

    bad = check_banned(post)
    if bad:
        print(f"금지 표현이 들어 있어 게시하지 않아요: {bad}")
        return 1

    out = IMG_DIR / post["id"]
    paths = render_images(post, out)
    print(f"이미지 {len(paths)}장 만들었어요.")
    if render_only:
        return 0

    commit_push(f"images: {post['id']}")

    if no_post:
        print("테스트 모드: 이미지만 올리고 게시는 하지 않았어요.")
        return 0

    token = os.environ["IG_TOKEN"].strip()
    ig_id = os.environ["IG_USER_ID"].strip()
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    base = f"https://raw.githubusercontent.com/{repo}/{branch}/images/{post['id']}"
    urls = [f"{base}/{p.name}" for p in paths]

    media_id = publish_carousel(ig_id, token, urls, post["caption"])
    print(f"게시 완료! media id: {media_id}")

    state["posted"].append({"id": post["id"], "date": today, "media_id": media_id})
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    # 오래된 이미지 폴더 정리 (최근 3개만 남김)
    keep = {p["id"] for p in state["posted"][-3:]}
    for d in IMG_DIR.iterdir():
        if d.is_dir() and d.name not in keep:
            for f in d.iterdir():
                f.unlink()
            d.rmdir()
    commit_push(f"posted: {post['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
