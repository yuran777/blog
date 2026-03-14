"""
네이버 블로그 맛집 글 자동 생성 슬랙봇
========================================
사용법 (슬랙 채널에 입력):
  식당이름: 을지로 XX
  키워드: 을지로 맛집, 데이트, 분위기 좋은
  사진: 📎 (첨부)

GitHub Actions Secrets 필요:
  ANTHROPIC_API_KEY
  SLACK_BOT_TOKEN        (xoxb-...)  ← 슬랙 앱 Bot Token
  SLACK_SIGNING_SECRET               ← 슬랙 앱 Signing Secret
  SLACK_BLOG_CHANNEL_ID  (C...)      ← 봇이 감지할 채널 ID

실행 방식: FastAPI 서버로 슬랙 이벤트 수신
  → Railway / Render / fly.io 중 하나에 배포 추천 (무료 플랜 있음)
"""

import os, json, re, urllib.request, urllib.parse, hmac, hashlib, time
from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.responses import JSONResponse

ANTHROPIC_API_KEY     = os.environ["ANTHROPIC_API_KEY"]
SLACK_BOT_TOKEN       = os.environ["SLACK_BOT_TOKEN"]
SLACK_SIGNING_SECRET  = os.environ["SLACK_SIGNING_SECRET"]
SLACK_BLOG_CHANNEL_ID = os.environ["SLACK_BLOG_CHANNEL_ID"]

app = FastAPI()

# ── 슬랙 서명 검증 ───────────────────────────────────────────────────────
def verify_slack(body: bytes, timestamp: str, signature: str) -> bool:
    if abs(time.time() - int(timestamp)) > 300:
        return False
    base = f"v0:{timestamp}:{body.decode()}"
    expected = "v0=" + hmac.new(
        SLACK_SIGNING_SECRET.encode(), base.encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)

# ── 슬랙 메시지 전송 ─────────────────────────────────────────────────────
def slack_post(channel: str, text: str, thread_ts: str = None):
    payload = {"channel": channel, "text": text}
    if thread_ts:
        payload["thread_ts"] = thread_ts
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        "https://slack.com/api/chat.postMessage", data=data,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {SLACK_BOT_TOKEN}"}
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())

# ── 카카오맵 / 네이버맵 웹 서칭 ─────────────────────────────────────────
def search_restaurant_info(name: str) -> dict:
    """카카오맵 + 네이버 검색으로 식당 기본 정보 수집"""
    results = {}

    # 카카오맵 로컬 API (REST)
    kakao_key = os.environ.get("KAKAO_REST_KEY", "")
    if kakao_key:
        url = (f"https://dapi.kakao.com/v2/local/search/keyword.json"
               f"?query={urllib.parse.quote(name)}&size=1")
        req = urllib.request.Request(url,
            headers={"Authorization": f"KakaoAK {kakao_key}"})
        try:
            with urllib.request.urlopen(req) as r:
                data = json.loads(r.read())
            if data.get("documents"):
                doc = data["documents"][0]
                results["kakao"] = {
                    "name":      doc.get("place_name"),
                    "address":   doc.get("road_address_name") or doc.get("address_name"),
                    "phone":     doc.get("phone"),
                    "category":  doc.get("category_name"),
                    "url":       doc.get("place_url"),
                }
        except Exception as e:
            results["kakao_error"] = str(e)

    # 네이버 로컬 API
    naver_id  = os.environ.get("NAVER_CLIENT_ID", "")
    naver_sec = os.environ.get("NAVER_CLIENT_SECRET", "")
    if naver_id and naver_sec:
        url = (f"https://openapi.naver.com/v1/search/local.json"
               f"?query={urllib.parse.quote(name)}&display=1")
        req = urllib.request.Request(url, headers={
            "X-Naver-Client-Id": naver_id,
            "X-Naver-Client-Secret": naver_sec,
        })
        try:
            with urllib.request.urlopen(req) as r:
                data = json.loads(r.read())
            if data.get("items"):
                item = data["items"][0]
                results["naver"] = {
                    "name":     re.sub(r"<[^>]+>", "", item.get("title", "")),
                    "address":  item.get("roadAddress") or item.get("address"),
                    "phone":    item.get("telephone"),
                    "category": item.get("category"),
                    "link":     item.get("link"),
                }
        except Exception as e:
            results["naver_error"] = str(e)

    return results

# ── Claude로 블로그 글 생성 ───────────────────────────────────────────────
BLOG_PROMPT = """당신은 네이버 블로그에 맛집 후기를 쓰는 블로거입니다.
아래 정보를 바탕으로 네이버 블로그 맛집 포스팅을 작성해주세요.

[식당 정보]
{restaurant_info}

[사용자 제공 키워드]
{keywords}

[사진 설명 - 글 안에 아래 형식으로 적절한 위치에 배치]
{photo_placeholders}
형식 예시: [사진: 가게 외관 전경], [사진: 대표 메뉴 클로즈업], [사진: 아늑한 내부 전경]
사진 설명은 그 위치에 어떤 사진이 들어가면 좋은지 구체적으로 묘사해주세요.

[블로그 글 구성 - 이 순서대로 빠짐없이 작성]

1. 제목
   - 검색 키워드가 자연스럽게 포함된 제목
   - 클릭하고 싶은 제목 (예: "~인 이유", "~다녀왔어요", "~솔직 후기")

2. 도입부 (2~3줄)
   - 방문 계기, 첫인상, 기대감

3. 📋 식당 기본 정보
   - 📍 주소
   - 🕐 운영시간 (오픈~마감, 브레이크타임, 정기휴무)
   - 📞 전화번호
   - 🅿️ 주차 여부 + 주변 주차 팁 (근처 공영/유료 주차장 언급)
   - 📦 포장 가능 여부
   - ⏳ 웨이팅 정보 (줄 서는 편인지, 피크타임, 웨이팅 앱 사용 여부)
   - 📅 예약 가능 여부
   - 🔗 네이버 예약 링크 (있으면)
   확실하지 않은 항목은 "방문 전 확인 추천"으로 표기

4. ⭐ 별점 & 한줄 총평
   - 별점: ★★★★☆ (X.X / 5.0)
   - 총평: 한 문장으로 핵심 요약

5. 가게 분위기 & 인테리어
   - 전체적인 분위기, 좌석 구성, 조명, 음악 등
   - [사진: 내부 전경 설명] 1~2개 삽입

6. 음식 소개
   - 맛, 비주얼, 양, 온도 등 디테일하게
   - [사진: 음식 설명] 2~3개 삽입

7. 메뉴 & 가격
   - 대표 메뉴와 가격대 (카카오맵/네이버맵 리뷰 참고)
   - 추천 메뉴 따로 표시

8. 재방문 의사
   - 재방문: ✅ 있음 / ❌ 없음 / 🤔 고민
   - 이유 한두 줄

9. 마무리 & 방문 팁
   - 추천 대상, 방문 시 유용한 팁 1~2가지

10. 해시태그
    - 30개 이상
    - 지역명 / 음식 종류 / 분위기 / 상황(데이트·혼밥·회식 등) 골고루
    - 형식: #을지로맛집 #을지로데이트 #직장인점심 ...

[말투 규칙]
- 친근한 일상 후기체 (~했어요, ~이에요, ~더라고요, ~인 것 같아요)
- 정보는 명확하게, 감상은 솔직하게
- 너무 광고스럽거나 과장된 표현 금지
- 각 섹션 제목은 이모지와 함께 표시
- 섹션 사이 줄바꿈 충분히

글만 출력. 다른 설명 없이."""

def generate_blog_post(name: str, keywords: str, info: dict,
                       photo_descriptions: list) -> str:
    kakao = info.get("kakao", {})
    naver = info.get("naver", {})
    info_text = f"""식당명: {name}
주소: {kakao.get('address') or naver.get('address') or '직접 입력 필요'}
전화: {kakao.get('phone') or naver.get('phone') or '직접 입력 필요'}
카테고리: {kakao.get('category') or naver.get('category') or ''}
카카오맵 URL: {kakao.get('url') or ''}
네이버 링크: {naver.get('link') or ''}

* 영업시간, 주차, 웨이팅, 예약, 포장 여부는 카카오맵/네이버맵 AI리뷰를 참고해 작성.
  확실하지 않은 항목은 "방문 전 확인 추천"으로 표기."""

    if photo_descriptions:
        photo_lines = "\n".join([f"[사진: {d}]" for d in photo_descriptions])
    else:
        defaults = ["가게 외관 또는 간판", "내부 인테리어 전경",
                    "대표 메뉴 메인 컷", "음식 디테일 클로즈업", "테이블 전체 구성"]
        photo_lines = "\n".join([f"[사진: {s}]" for s in defaults])

    prompt = BLOG_PROMPT.format(
        restaurant_info=info_text,
        keywords=keywords,
        photo_placeholders=photo_lines,
    )

    data = json.dumps({
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 3000,
        "messages": [{"role": "user", "content": prompt}]
    }).encode()

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=data,
        headers={"Content-Type": "application/json",
                 "x-api-key": ANTHROPIC_API_KEY,
                 "anthropic-version": "2023-06-01"}
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())["content"][0]["text"]

# ── 메시지 파싱 ──────────────────────────────────────────────────────────
def parse_message(text: str) -> dict:
    """슬랙 메시지에서 식당이름 / 키워드 추출"""
    name_match    = re.search(r"식당\s*이름\s*[:：]\s*(.+)", text)
    keyword_match = re.search(r"키워드\s*[:：]\s*(.+)", text)
    return {
        "name":     name_match.group(1).strip() if name_match else None,
        "keywords": keyword_match.group(1).strip() if keyword_match else "",
    }

# ── 백그라운드 처리 ──────────────────────────────────────────────────────
def process_blog_request(channel: str, ts: str, text: str, photo_descriptions: list):
    parsed = parse_message(text)
    if not parsed["name"]:
        slack_post(channel,
            "❗ 식당 이름을 찾지 못했어요.\n\n"
            "아래 형식으로 입력해주세요:\n"
            "```\n식당이름: 을지로 XX\n키워드: 을지로 맛집, 데이트\n사진설명: 외관, 파스타 클로즈업, 내부 전경\n```",
            thread_ts=ts)
        return

    name     = parsed["name"]
    keywords = parsed["keywords"]

    slack_post(channel, f"🔍 *{name}* 정보 검색 중이에요...", thread_ts=ts)

    info = search_restaurant_info(name)

    slack_post(channel, "✍️ 블로그 글 생성 중이에요! 잠깐만요...", thread_ts=ts)

    try:
        blog = generate_blog_post(name, keywords, info, photo_descriptions)

        # 슬랙 메시지 길이 제한(3000자) 때문에 두 번에 나눠서 전송
        half = len(blog) // 2
        split_at = blog.rfind("\n", 0, half + 500)
        if split_at == -1:
            split_at = half

        slack_post(channel, f"📝 *블로그 초안 (1/2)*\n\n{blog[:split_at]}", thread_ts=ts)
        slack_post(channel, f"📝 *블로그 초안 (2/2)*\n\n{blog[split_at:]}", thread_ts=ts)
        slack_post(channel,
            "✅ 완성! 위 내용을 복사해서 네이버 블로그에 붙여넣으세요.\n"
            "📌 [사진: 설명] 위치에 해당 사진을 삽입해주세요.",
            thread_ts=ts)
    except Exception as e:
        slack_post(channel, f"❌ 글 생성 중 오류가 났어요: {str(e)}", thread_ts=ts)

# ── FastAPI 엔드포인트 ───────────────────────────────────────────────────
@app.post("/slack/events")
async def slack_events(request: Request, background_tasks: BackgroundTasks):
    body      = await request.body()
    timestamp = request.headers.get("X-Slack-Request-Timestamp", "")
    signature = request.headers.get("X-Slack-Signature", "")

    if not verify_slack(body, timestamp, signature):
        return JSONResponse(status_code=403, content={"error": "invalid signature"})

    payload = json.loads(body)

    # URL 검증 (슬랙 앱 등록 시 한 번만)
    if payload.get("type") == "url_verification":
        return JSONResponse({"challenge": payload["challenge"]})

    event = payload.get("event", {})

    # 봇 자신의 메시지는 무시
    if event.get("bot_id") or event.get("subtype") == "bot_message":
        return JSONResponse({"ok": True})

    # 지정 채널의 일반 메시지만 처리
    if (event.get("type") == "message"
            and event.get("channel") == SLACK_BLOG_CHANNEL_ID
            and "식당이름" in event.get("text", "")):

        channel    = event["channel"]
        ts         = event["ts"]
        text       = event.get("text", "")
        # 사진 설명 파싱 (입력: "사진설명: 외관, 파스타, 내부" 형식)
        photo_match = __import__('re').search(r"사진\s*설명\s*[:：]\s*(.+)", text)
        if photo_match:
            photo_descriptions = [p.strip() for p in photo_match.group(1).split(",")]
        else:
            photo_descriptions = []  # 없으면 기본 슬롯 사용

        background_tasks.add_task(process_blog_request, channel, ts, text, photo_descriptions)

    return JSONResponse({"ok": True})

@app.get("/")
def health():
    return {"status": "ok", "service": "blog-bot"}
