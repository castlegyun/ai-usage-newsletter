# AI 활용 노트

사람들이 AI를 직접 써 본 기록을 다섯 곳에서 모아, 5건을 골라 한국어로 요약하고 검수한 뒤 텔레그램으로 보내는 뉴스레터 에이전트입니다.
설계 이유와 실행 결과는 **[REPORT.md](REPORT.md)**에 있습니다.

## 실행

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS·Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS·Linux: cp. 그다음 OPENAI_API_KEY 와 TELEGRAM_BOT_TOKEN 을 채웁니다
python telegram_setup.py        # 봇에게 메시지를 한 번 보낸 뒤 실행하면 받는 사람 번호를 찾아 줍니다
python newsletter.py            # DRY_RUN=1 이면 화면에만 출력하고, 0 이면 텔레그램으로 보냅니다
```

LINUX DO는 브라우저로 받아 둔 목록이 있을 때만 읽습니다. 없으면 이유를 기록하고 나머지 네 곳으로 진행합니다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `newsletter.py` | 다섯 단계를 잇는 그래프, 발행, 기록 |
| `sources.py` | 수집 |
| `editor.py` | 선별·요약·검수에 쓰는 모델 호출과 코드 검사 |
| `reader.md` | 독자와 선별 기준 |
| `linuxdo_bodies.py` | 고른 LINUX DO 글의 본문을 브라우저로 받기(선택) |
| `telegram_setup.py` | 텔레그램 받는 사람 번호 찾기 |
| `runs/` | 실행마다 남는 점수, 탈락 이유, 검수 결과 |
| `tests/` | `test_flow.py`(키 없이 흐름 확인), `test_judge.py`(검수 모델 확인, 키 필요) |
