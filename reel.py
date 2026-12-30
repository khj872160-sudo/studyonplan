#!/usr/bin/env python3
"""스터디온플랜 릴스 자동 게시 프로그램.

하는 일 (순서대로)
 1. reels.json 에서 아직 안 올린 첫 번째 릴스를 고른다.
 2. 금지 표현이 있으면 게시하지 않고 멈춘다.
 3. 대사를 무료 AI 목소리로 읽게 하고(빠르게), 자막 화면을 만든다.
 4. 화면 + 목소리를 합쳐 세로 영상(mp4)을 만든다.
 5. 인스타그램에 릴스로 올린다.
 6. 올린 기록(posted_reels.json)을 저장한다.

실행 방법
  python reel.py               실제 게시
  python reel.py --no-post     영상만 만들고 게시는 하지 않음 (테스트)
  python reel.py --render-only 이 컴퓨터에서 영상만 만들어 봄 (git/인스타 사용 안 함)
"""
import asyncio
import datetime
import io
import json
import math
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

import run  # 카드뉴스 프로그램의 공용 부품(문구 처리, 인스타 API 등)을 가져다 씁니다.

ROOT = pathlib.Path(__file__).resolve().parent
REELS_FILE = ROOT / "reels.json"
STATE_FILE = ROOT / "posted_reels.json"
OUT_DIR = pathlib.Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "reel_out"  # 임시 작업 폴더 (저장소 밖)
MEDIA_DIR = ROOT / "reels_media"     # 예비 방법에서만 사용
FPS = 30
W, H = 1080, 1920
VOICE = os.environ.get("REEL_VOICE", "ko-KR-SunHiNeural")
RATE = os.environ.get("REEL_RATE", "+25%")   # 말 속도 (빠르게)
GAP = 0.30                                   # 문장 사이 쉬는 시간(초)

CTA_LINE = {
    "say": "내 학점이 얼마나 인정될지 궁금하다면, 프로필 링크에서 무료 학점 진단을 신청해 보세요.",
    "show": "내 학점, 얼마나 인정될까?\n[[프로필 링크]]에서 무료 학점 진단",
}

CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{width:1080px;height:1920px;font-family:'Noto Sans CJK KR','Noto Sans KR',sans-serif;color:#fff;position:relative;overflow:hidden;word-break:keep-all}
.bg0{background:linear-gradient(170deg,#1d4ed8,#2563eb 55%,#60a5fa)}
.bg1{background:linear-gradient(170deg,#1e3a8a,#1d4ed8 60%,#3b82f6)}
.top{position:absolute;top:150px;left:80px;right:80px;display:flex;justify-content:space-between;align-items:center;font-size:32px;font-weight:700;color:#dbe8ff}
.pill{background:rgba(255,255,255,.2);border-radius:999px;padding:12px 28px;font-size:28px;font-weight:700;color:#fff}
.wrap{position:absolute;left:80px;right:80px;top:300px;bottom:520px;display:flex;flex-direction:column;justify-content:center}
.in{width:100%;transform-origin:left center}
.txt{font-size:112px;line-height:1.36;font-weight:900;letter-spacing:-2px}
.txt em{font-style:normal;color:#fde68a}
.bar{position:absolute;left:80px;right:80px;top:112px;display:flex;gap:10px}
.bar i{flex:1;height:8px;border-radius:4px;background:rgba(255,255,255,.28)}
.bar i.on{background:#fff}
.src{position:absolute;left:80px;right:80px;bottom:470px;font-size:26px;color:#cfe0ff}
"""

FIT_JS = """() => {
  const w = document.querySelector('.wrap'), i = document.querySelector('.in');
  i.style.transform = 'none';
  const s = Math.min(1, w.clientHeight / i.scrollHeight);
  i.style.transform = 'scale(' + s + ')';
  return s;
}"""


def die(msg):
    print(msg)
    sys.exit(1)


# ---------------------------------------------------------------- 문구 검사
def reel_text(reel):
    parts = [reel["caption"], reel.get("title", "")]
    for ln in reel["lines"]:
        parts.append(run.plain(ln["say"]))
        parts.append(run.plain(ln["show"]))
    return "\n".join(parts)


def check_banned(reel):
    text = reel_text(reel)
    return [w for w in run.BANNED if w in text]


# ---------------------------------------------------------------- 화면(자막)
def render_frames(reel, lines, out_dir):
    from playwright.sync_api import sync_playwright

    total = len(lines)
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        pg = browser.new_page(viewport={"width": W, "height": H})
        for i, ln in enumerate(lines):
            bar = "".join(f'<i class="{"on" if k <= i else ""}"></i>' for k in range(total))
            show = run.fmt(ln["show"]).replace("\n", "<br>")
            html = (
                f'<html><head><meta charset="utf-8"><style>{CSS}</style></head>'
                f'<body class="bg{i % 2}"><div class="bar">{bar}</div>'
                f'<div class="top"><span>{run.BRAND}</span><span class="pill">{run.SERIES}</span></div>'
                f'<div class="wrap"><div class="in"><div class="txt">{show}</div></div></div>'
                f'<div class="src">{run.esc(reel.get("source", ""))}</div></body></html>'
            )
            pg.set_content(html)
            pg.wait_for_timeout(150)
            scale = pg.evaluate(FIT_JS)
            if scale < 0.8:
                print(f"  ! {i + 1}번 화면은 글이 많아 {scale:.2f}배로 줄였어요.")
            path = out_dir / f"f{i:02d}.png"
            path.write_bytes(pg.screenshot())
            paths.append(path)
        browser.close()
    return paths


# ---------------------------------------------------------------- 목소리
def tts_edge(text, out):
    import edge_tts

    async def go():
        await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(out))

    asyncio.run(asyncio.wait_for(go(), 60))


def tts_gtts(text, out):
    from gtts import gTTS

    gTTS(text=text, lang="ko").save(str(out))
    # gTTS 는 속도 조절이 안 되므로 나중에 ffmpeg 로 빠르게 만든다.
    return 1.25


def tts_dummy(text, out):
    """시험용: 글자 수에 비례한 무음 (실제 목소리 아님)."""
    secs = max(1.2, len(text) * 0.085)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
         "-t", f"{secs:.2f}", "-c:a", "libmp3lame", str(out)], check=True)


def speak(text, out):
    """목소리 파일(mp3)을 만들고, 추가로 빠르게 할 배율을 돌려준다."""
    order = os.environ.get("REEL_TTS", "edge,gtts").split(",")
    last = None
    for name in order:
        for attempt in range(3):
            try:
                if name == "edge":
                    tts_edge(text, out)
                    speed = 1.0
                elif name == "gtts":
                    speed = tts_gtts(text, out)
                elif name == "dummy":
                    tts_dummy(text, out)
                    speed = 1.0
                else:
                    break
                if out.exists() and out.stat().st_size > 500:
                    return speed
                raise RuntimeError("빈 음성 파일")
            except Exception as e:  # noqa: BLE001
                last = e
                print(f"  목소리({name}) 시도 {attempt + 1} 실패: {type(e).__name__} {str(e)[:120]}")
                time.sleep(3)
    die(f"목소리를 만들지 못했어요. 마지막 오류: {last}")


def probe(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


# ---------------------------------------------------------------- 영상
def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def build_video(reel, work, out_mp4):
    lines = list(reel["lines"]) + [CTA_LINE]
    work.mkdir(parents=True, exist_ok=True)
    frames = render_frames(reel, lines, work)
    clips = []
    for i, (ln, frame) in enumerate(zip(lines, frames)):
        raw = work / f"v{i:02d}.mp3"
        speed = speak(run.plain(ln["say"]), raw)
        wav = work / f"v{i:02d}.wav"
        af = (f"atempo={speed}," if speed != 1.0 else "") + f"apad=pad_dur={GAP}"
        ff("-i", str(raw), "-af", af, "-ar", "44100", "-ac", "1", str(wav))
        dur = probe(wav)
        n = math.ceil(dur * FPS)
        clip = work / f"c{i:02d}.mp4"
        vf = (f"scale=1620:2880,zoompan=z='1+0.0005*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":d={n}:s={W}x{H}:fps={FPS},fade=t=in:st=0:d=0.12,format=yuv420p")
        ff("-i", str(frame), "-i", str(wav), "-vf", vf, "-t", f"{dur:.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", "-shortest", str(clip))
        clips.append(clip)
        print(f"  {i + 1}/{len(lines)} 만들었어요 ({dur:.1f}초)")
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ff("-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset", "veryfast",
       "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "128k",
       "-ar", "44100", "-movflags", "+faststart", "-use_editlist", "0", str(out_mp4))
    total = probe(out_mp4)
    print(f"영상 완성: {out_mp4.name} ({total:.1f}초, {out_mp4.stat().st_size / 1e6:.1f}MB)")
    if total < 3 or total > 90:
        die(f"영상 길이가 이상해요: {total:.1f}초")
    return total


# ---------------------------------------------------------------- 인스타그램
def wait_container(token, container, tries=60):
    for _ in range(tries):  # 최대 10분
        r = run.api("GET", container, {"fields": "status_code", "access_token": token})
        st = r.get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"릴스 준비 실패: {st} {r}")
        time.sleep(10)
    raise RuntimeError("릴스 준비가 10분 안에 끝나지 않았어요.")


def upload_bytes(container, token, mp4):
    size = mp4.stat().st_size
    last = None
    for ver in ("v21.0", ""):
        url = f"https://rupload.facebook.com/ig-api-upload/{ver + '/' if ver else ''}{container}"
        req = urllib.request.Request(
            url, data=mp4.read_bytes(), method="POST",
            headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                body = r.read().decode(errors="replace")
                if '"success"' in body and "true" in body:
                    return
                last = body
        except urllib.error.HTTPError as e:
            last = f"{e.code} {e.read().decode(errors='replace')}"
    raise RuntimeError(f"영상 올리기 실패: {last}")


def publish_reel_upload(ig_id, token, mp4, caption):
    r = run.api("POST", f"{ig_id}/media", {
        "media_type": "REELS", "upload_type": "resumable", "caption": caption,
        "share_to_feed": "true", "access_token": token})
    container = r["id"]
    upload_bytes(container, token, mp4)
    wait_container(token, container)
    return run.api("POST", f"{ig_id}/media_publish", {"creation_id": container, "access_token": token})["id"]


def wait_video_url(url, timeout=150):
    end = time.time() + timeout
    while time.time() < end:
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "studyonplan-bot"})
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 200:
                    return
        except Exception:  # noqa: BLE001
            pass
        time.sleep(5)
    raise RuntimeError(f"영상 주소가 열리지 않아요: {url}")


def publish_reel_url(ig_id, token, mp4, reel_id, caption):
    """예비 방법: 영상을 저장소에 올리고 그 주소를 인스타에 알려준다."""
    MEDIA_DIR.mkdir(exist_ok=True)
    dest = MEDIA_DIR / f"{reel_id}.mp4"
    shutil.copy(mp4, dest)
    run.commit_push(f"reel media: {reel_id}")
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/reels_media/{reel_id}.mp4"
    wait_video_url(url)
    r = run.api("POST", f"{ig_id}/media", {
        "media_type": "REELS", "video_url": url, "caption": caption,
        "share_to_feed": "true", "access_token": token})
    container = r["id"]
    wait_container(token, container)
    return run.api("POST", f"{ig_id}/media_publish", {"creation_id": container, "access_token": token})["id"]


# ---------------------------------------------------------------- 메인
def main(argv):
    render_only = "--render-only" in argv
    no_post = "--no-post" in argv
    reels = run.load_json(REELS_FILE, [])
    state = run.load_json(STATE_FILE, {"posted": []})
    today = datetime.datetime.now(run.KST).date().isoformat()

    if not (render_only or no_post) and not os.environ.get("FORCE"):
        if any(p.get("date") == today for p in state["posted"]):
            print(f"오늘({today})은 이미 릴스를 게시했어요. 건너뜁니다.")
            return 0

    done = {p["id"] for p in state["posted"]}
    reel = next((r for r in reels if r["id"] not in done), None)
    if reel is None:
        print("올릴 릴스가 더 없어요. reels.json 에 새 릴스를 추가해 주세요.")
        return 1
    print(f"오늘의 릴스: {reel['id']} - {reel.get('title', '')}")

    bad = check_banned(reel)
    if bad:
        print(f"금지 표현이 들어 있어 게시하지 않아요: {bad}")
        return 1

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    mp4 = OUT_DIR / f"{reel['id']}.mp4"
    build_video(reel, OUT_DIR / "work", mp4)
    if render_only or no_post:
        print("테스트 모드: 영상만 만들고 게시는 하지 않았어요.")
        return 0

    token = os.environ["IG_TOKEN"].strip()
    ig_id = os.environ["IG_USER_ID"].strip()
    try:
        media_id = publish_reel_upload(ig_id, token, mp4, reel["caption"])
    except Exception as e:  # noqa: BLE001
        print(f"직접 올리기 실패, 예비 방법으로 다시 시도해요: {e}")
        media_id = publish_reel_url(ig_id, token, mp4, reel["id"], reel["caption"])
    print(f"릴스 게시 완료! media id: {media_id}")

    state["posted"].append({"id": reel["id"], "date": today, "media_id": media_id})
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    # 예비 방법으로 올린 영상 파일은 최근 2개만 남김
    if MEDIA_DIR.exists():
        keep = {f"{p['id']}.mp4" for p in state["posted"][-2:]}
        for f in MEDIA_DIR.glob("*.mp4"):
            if f.name not in keep:
                f.unlink()
    shutil.rmtree(OUT_DIR, ignore_errors=True)
    run.git("add", "posted_reels.json", *(["reels_media"] if MEDIA_DIR.exists() else []))
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
        run.git("commit", "-m", f"posted reel: {reel['id']}")
        run.git("push")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
