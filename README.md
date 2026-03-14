# 🍽️ 네이버 블로그 맛집 글 자동 생성 슬랙봇

슬랙에 식당 이름 + 키워드 + 사진을 입력하면 네이버 블로그용 맛집 포스팅을 자동으로 만들어줘요.

---

## 📋 사용법

슬랙 채널에 아래 형식으로 입력:

```
식당이름: 을지로 XX
키워드: 을지로 맛집, 직장인 점심, 한식
```
사진은 같이 첨부하면 [📷 사진N] 위치 마커가 글 안에 들어가요.

---

## 🛠️ 셋업 가이드

### 1단계 — Slack 앱 만들기

1. https://api.slack.com/apps → **Create New App** → From scratch
2. **OAuth & Permissions** → Bot Token Scopes 추가:
   - `chat:write`
   - `channels:history`
   - `files:read`
3. **Install App** → 워크스페이스에 설치 → `Bot User OAuth Token` 복사 (`xoxb-...`)
4. **Basic Information** → **Signing Secret** 복사
5. 봇을 사용할 채널에 `/invite @봇이름`

### 2단계 — API 키 발급 (선택사항, 있으면 정보 더 풍부해짐)

| API | 발급 위치 | 비용 |
|-----|---------|------|
| 카카오맵 REST | developers.kakao.com | 무료 |
| 네이버 로컬 | developers.naver.com | 무료 |

### 3단계 — Railway에 배포 (무료, 추천)

1. https://railway.app → **New Project** → **Deploy from GitHub repo**
2. 이 레포 연결
3. **Variables** 탭에서 환경변수 등록:

```
ANTHROPIC_API_KEY=sk-ant-...
SLACK_BOT_TOKEN=xoxb-...
SLACK_SIGNING_SECRET=...
SLACK_BLOG_CHANNEL_ID=C...
KAKAO_REST_KEY=...          (선택)
NAVER_CLIENT_ID=...         (선택)
NAVER_CLIENT_SECRET=...     (선택)
```

4. 배포 완료 후 URL 복사 (예: `https://blog-bot-xxx.railway.app`)

### 4단계 — Slack 이벤트 연결

1. Slack 앱 설정 → **Event Subscriptions** → Enable
2. Request URL: `https://your-railway-url.railway.app/slack/events`
3. Subscribe to bot events → `message.channels` 추가
4. Save

---

## 📁 파일 구조

```
blog_bot.py        ← 메인 봇 코드
requirements.txt   ← 패키지
Procfile           ← Railway/Render 실행 명령
```

---

## 📝 생성되는 블로그 글 구성

1. **제목** — SEO 키워드 포함
2. **도입부** — 방문 계기
3. **기본 정보** — 주소, 영업시간, 전화, 주차, 예약
4. **⭐ 별점 & 총평**
5. **분위기 & 인테리어** — [📷 사진1]
6. **음식 소개** — [📷 사진2][📷 사진3]
7. **메뉴 소개**
8. **재방문 의사**
9. **마무리 & 팁**
10. **해시태그 30개+**
# blog
