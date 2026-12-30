#!/usr/bin/env python3
"""현진쌤 계정 릴스 자동 게시 (reel.py 를 가져다 씁니다).

  python hj_reel.py               실제 게시
  python hj_reel.py --no-post     영상 만들기 + 계정 연결 확인 (게시 안 함)
"""
import os
import pathlib
import sys

import hj_run  # 현진쌤 이름·색 설정을 적용합니다
import reel
import run

ROOT = pathlib.Path(__file__).resolve().parent
reel.REELS_FILE = ROOT / "hj_reels.json"
reel.STATE_FILE = ROOT / "hj_posted_reels.json"
reel.CTA_LINE = {
    "say": "내 학점이 얼마나 인정될지 궁금하다면, 현진쌤에게 프로필 링크로 편하게 문의해 주세요.",
    "show": "궁금한 건\n[[현진쌤]]에게!",
}
reel.CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{width:1080px;height:1920px;font-family:'Noto Sans CJK KR','Noto Sans KR',sans-serif;color:#5b3a49;position:relative;overflow:hidden;word-break:keep-all}
.bg0{background:linear-gradient(170deg,#ffd6e7,#ffe9d2 60%,#fff3c9)}
.bg1{background:linear-gradient(170deg,#ecdfff,#ffd6e7 70%,#ffe9d2)}
body::before{content:"";position:absolute;right:-120px;top:-120px;width:420px;height:420px;border-radius:50%;background:#fff;opacity:.45}
body::after{content:"";position:absolute;left:-150px;bottom:-150px;width:480px;height:480px;border-radius:50%;background:#d9ecff;opacity:.6}
.top{position:absolute;top:150px;left:80px;right:80px;display:flex;justify-content:space-between;align-items:center;font-size:32px;font-weight:700;color:#c0527f;z-index:2}
.pill{background:#fff;border:3px solid #f9a8c9;border-radius:999px;padding:10px 26px;font-size:28px;font-weight:700;color:#ec4899;transform:rotate(-2deg)}
.wrap{position:absolute;left:80px;right:80px;top:300px;bottom:520px;display:flex;flex-direction:column;justify-content:center;z-index:2}
.in{width:100%;transform-origin:left center}
.txt{font-size:112px;line-height:1.36;font-weight:900;letter-spacing:-2px}
.txt em{font-style:normal;color:#ec4899;background:linear-gradient(transparent 62%,#fff 62%);padding:0 6px}
.bar{position:absolute;left:80px;right:80px;top:112px;display:flex;gap:10px;z-index:2}
.bar i{flex:1;height:10px;border-radius:5px;background:rgba(236,72,153,.22)}
.bar i.on{background:#ec4899}
.src{position:absolute;left:80px;right:80px;bottom:470px;font-size:26px;color:#c08aa5;z-index:2}
"""
_orig_main = reel.main


def main(argv):
    if "--no-post" in argv:
        hj_run.check_account(os.environ["IG_USER_ID"].strip(), os.environ["IG_TOKEN"].strip())
    return _orig_main(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
