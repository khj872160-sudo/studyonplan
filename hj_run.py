#!/usr/bin/env python3
"""현진쌤 계정 카드뉴스 자동 게시 (스터디온플랜 프로그램 run.py 를 가져다 씁니다).

  python hj_run.py               실제 게시
  python hj_run.py --no-post     이미지 만들기 + 계정 연결 확인 (게시 안 함)
  python hj_run.py --render-only 이 컴퓨터에서 이미지만 만들어 봄
"""
import datetime
import json
import os
import pathlib
import sys

import run

ROOT = pathlib.Path(__file__).resolve().parent
POSTS_FILE = ROOT / "hj_posts.json"
STATE_FILE = ROOT / "hj_posted.json"
IMG_DIR = ROOT / "images_hj"

run.BRAND = "현진쌤의 학점노트"
run.SERIES = "오늘의 학점 한 스푼"

THEME = """
body{background:#fff6ee;color:#5b3a49;
 background-image:radial-gradient(#ffd9e6 4px,transparent 5px),radial-gradient(#ffe9a8 3px,transparent 4px);
 background-size:90px 90px,140px 140px;background-position:0 0,45px 60px}
body::before{content:"";position:absolute;right:-90px;top:-90px;width:300px;height:300px;border-radius:50%;background:#ffd3e4;opacity:.75}
body::after{content:"";position:absolute;left:-110px;bottom:-110px;width:340px;height:340px;border-radius:50%;background:#d9ecff;opacity:.8}
.top,.wrap,.foot{z-index:2}
.top{color:#ec4899;font-size:30px}
.top span:last-child{color:#c08aa5}
h1{color:#5b3a49;font-size:88px;letter-spacing:-1px}
h2{color:#5b3a49;font-size:62px}
h2 em,h1 em{color:#ec4899;background:linear-gradient(transparent 62%,#ffd3e4 62%);padding:0 6px}
p.lead{color:#8a6475}
.card{background:#fff;border:3px dashed #f6a6c6;border-radius:44px;box-shadow:0 10px 0 #ffe3ee}
.card b{color:#ec4899}
.sm{color:#6b4a59}
.num{background:#ec4899;box-shadow:0 5px 0 #f9a8c9}
.big{color:#ec4899}
.pill{background:#fff1b8;color:#8a5a00;transform:rotate(-3deg);border:3px solid #ffe28a}
.foot{color:#c08aa5}
.cover{background:linear-gradient(160deg,#ffd6e7,#ffe9d2 60%,#fff3c9);color:#5b3a49}
.cover .top,.cover .top span:last-child,.cover .foot{color:#c0527f}
.cover h1 em{color:#ec4899;background:linear-gradient(transparent 62%,#fff 62%)}
.cover .pill{background:#fff;color:#ec4899;border:3px solid #f9a8c9}
.cover p.lead{color:#8a6475}
.cta{background:linear-gradient(160deg,#ecdfff,#ffd6e7);color:#5b3a49}
.cta .top,.cta .top span:last-child,.cta .foot{color:#9a6fc0}
.cta h2{color:#5b3a49}
.btn{background:#ec4899;color:#fff;border-radius:999px;box-shadow:0 10px 0 #c0327a;text-align:center}
.btn small{color:#ffe3ee}
"""
run.CSS = run.CSS + THEME

_orig_build_slide = run.build_slide


def build_slide(sl, n, total, source):
    if sl["type"] == "cta":
        inner = (
            '<h2>궁금한 건<br><em>현진쌤</em>에게!</h2>'
            '<p class="lead">내 학점이 얼마나 인정될지<br>같이 살펴봐요</p>'
            '<div class="btn">무료 학점 진단<small>프로필 링크에서 상담 신청 ♥</small></div>'
        )
        return run.page(inner, "cta", n, total, source)
    return _orig_build_slide(sl, n, total, source)


run.build_slide = build_slide


def check_account(ig_id, token):
    """토큰과 계정 번호가 맞는지 확인한다 (게시하지 않음)."""
    r = run.api("GET", ig_id, {"fields": "username", "access_token": token})
    print(f"연결된 계정: @{r.get('username')}")
    return r.get("username")


def main(argv):
    render_only = "--render-only" in argv
    no_post = "--no-post" in argv
    posts = run.load_json(POSTS_FILE, [])
    state = run.load_json(STATE_FILE, {"posted": []})
    today = datetime.datetime.now(run.KST).date().isoformat()

    if no_post:
        check_account(os.environ["IG_USER_ID"].strip(), os.environ["IG_TOKEN"].strip())

    if not (render_only or no_post) and not os.environ.get("FORCE"):
        if any(p.get("date") == today for p in state["posted"]):
            print(f"오늘({today})은 이미 게시했어요. 건너뜁니다.")
            return 0

    post = run.pick_next(posts, state)
    if post is None:
        print("올릴 글이 더 없어요. hj_posts.json 에 새 글을 추가해 주세요.")
        return 1
    print(f"오늘의 글: {post['id']} - {post.get('title', '')}")

    bad = run.check_banned(post)
    if bad:
        print(f"금지 표현이 들어 있어 게시하지 않아요: {bad}")
        return 1

    out = IMG_DIR / post["id"]
    paths = run.render_images(post, out)
    print(f"이미지 {len(paths)}장 만들었어요.")
    if render_only:
        return 0

    run.commit_push(f"hj images: {post['id']}")
    if no_post:
        print("테스트 모드: 이미지만 올리고 게시는 하지 않았어요.")
        return 0

    token = os.environ["IG_TOKEN"].strip()
    ig_id = os.environ["IG_USER_ID"].strip()
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    base = f"https://raw.githubusercontent.com/{repo}/{branch}/images_hj/{post['id']}"
    urls = [f"{base}/{p.name}" for p in paths]

    media_id = run.publish_carousel(ig_id, token, urls, post["caption"])
    print(f"게시 완료! media id: {media_id}")

    state["posted"].append({"id": post["id"], "date": today, "media_id": media_id})
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    keep = {p["id"] for p in state["posted"][-3:]}
    for d in IMG_DIR.iterdir():
        if d.is_dir() and d.name not in keep:
            for f in d.iterdir():
                f.unlink()
            d.rmdir()
    run.commit_push(f"hj posted: {post['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
