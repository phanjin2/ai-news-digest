# ai-news-digest

AI 회사 소식 넷(Claude Code 릴리스, Codex 릴리스, Anthropic 뉴스, OpenAI 뉴스)을 모아, 소식마다 한국어 헤드라인, 한 줄 핵심, 왜 중요한가를 붙여 주는 Claude Code 플러그인입니다. 릴리스의 항목 수는 스크립트가 세고, Claude는 분류와 해설만 합니다. 결과는 끝나기 직전에 도는 검사(Stop 훅)가 가져온 원본과 대조합니다.

## 요구사항

- Linux 또는 Windows의 WSL(Ubuntu 등). macOS에서도 돌 것으로 보지만 시험하지 않았습니다.
- Claude Code
- python3 3.9 이상. 표준 라이브러리만 쓰므로 따로 설치할 패키지는 없습니다.
- 인터넷 연결(api.github.com, www.anthropic.com, openai.com)

## 설치

```bash
claude plugin marketplace add <사용자>/<저장소>
claude plugin install ai-news-digest@hanjinny-news
```

`<사용자>/<저장소>`는 이 플러그인이 든 GitHub 저장소입니다.

## 쓰는 법

대화창에서 부릅니다. 인자는 `이름=값`으로 주고, 여러 값은 쉼표로 잇습니다.

```text
/ai-news-digest:report
/ai-news-digest:report sources=claude-code,codex depth=detail
/ai-news-digest:report range=new
/ai-news-digest:report sources=openai-news limit=3 output=file out_dir=~/ai-news
```

| 이름 | 값 | 생략하면 |
|---|---|---|
| `sources` | `claude-code`, `codex`, `anthropic-news`, `openai-news` | 넷 다 |
| `range` | `recent`(최근), `new`(지난번 이후 새 것만) | `recent` |
| `depth` | `brief`(헤드라인, 한 줄 핵심), `detail`(여기에 왜 중요한가, 원문 링크, 릴리스면 항목 수) | `brief` |
| `categories` | `new`, `changed`, `fixed`, `deprecating`, `other` 중 대화창에 보일 것. 결과 파일에는 전부 담깁니다 | 다섯 다 |
| `output` | `chat`(대화창), `file`(파일) | `chat` |
| `limit` | 소스마다 최대 몇 개(1~50) | `5` |
| `out_dir` | `output=file`일 때 결과 파일을 둘 폴더 | 지금 폴더의 `ai-news-reports/` |

분류의 뜻: `new` 새로 나온 것, `changed` 바뀐 것, `fixed` 고친 것, `deprecating` 곧 바뀌거나 없어질 것, `other` 그 밖 소식. 릴리스 하나는 소식 하나이고 대표 분류 하나를 고릅니다.

`range=new`에서 새 글이 `limit`보다 많으면 게시 날짜가 가장 오래된 것부터 `limit`개를 다루고, 남은 것은 다음 실행에서 다룹니다. 처음 실행할 때는 최근 `limit`개를 다루고, 그때 목록 전체를 "본 것"으로 기록해 오래된 글을 거슬러 다루지 않습니다.

OpenAI 뉴스는 RSS의 소개문만 쓰므로 "왜 중요한가"를 비워 둡니다.

## 결과 파일

검사를 통과하면 결과가 확정되어 아래에 놓입니다. `<시각>`은 UTC `YYYYMMDDTHHMMSSZ`입니다.

- `<데이터 폴더>/records/<시각>.json` — 결과(소식마다 `source`, `id`, `title`, `link`, `date`, `category`, `headline`, `lead`, `why`, 릴리스면 `counts`)
- `<데이터 폴더>/records/<시각>.fetched.json` — 가져온 원본
- `output=file`이면 `out_dir`에도 같은 이름의 두 파일

데이터 폴더는 Claude Code가 플러그인마다 정해 주는 `${CLAUDE_PLUGIN_DATA}`입니다(마켓플레이스에서 설치했으면 `~/.claude/plugins/data/ai-news-digest-hanjinny-news/`). 이미 본 소식 기록(`seen/<소스>.json`)도 여기에 있습니다. 기록은 검사를 통과해 결과를 확정할 때만 바뀝니다.

작업 중 파일은 `/tmp/ai-news-digest/<세션 ID>/`에 둡니다.

## AI 없이 새 글 수만 세기 (`--probe`)

Claude를 부르지 않고, 본 소식 기록과 견줘 소스마다 새 글 수만 셉니다. 기록은 바꾸지 않습니다. 서버에서 주기적으로 돌려, 새 글이 있을 때만 리포트를 부르는 데 씁니다.

```bash
<플러그인 폴더>/bin/ai-news-fetch --probe --data-dir ~/.claude/plugins/data/ai-news-digest-hanjinny-news
```

```text
claude-code: 새 글 0개
codex: 새 글 1개
anthropic-news: 새 글 0개
openai-news: 새 글 0개
합계: 새 글 1개
{"new": {"claude-code": 0, "codex": 1, "anthropic-news": 0, "openai-news": 0}, "total": 1, "failed": [], "no_record": []}
```

마지막 줄은 JSON 한 줄입니다. `failed`는 받지 못한 소스, `no_record`는 아직 기록이 없는(한 번도 확정한 적 없는) 소스입니다. `sources=`로 소스를 고를 수 있습니다.

## 저장한 결과를 다시 검사하기

```bash
<플러그인 폴더>/bin/ai-news-check <시각>.json <시각>.fetched.json
```

통과하면 "검사 통과"와 종료 코드 0, 걸리면 이유와 종료 코드 1을 냅니다. 파일은 옮기지 않습니다.

## 알아 둘 것

- 모든 요청에 `User-Agent: ai-news-digest/0.1`을 붙입니다. 토큰 없는 GitHub API는 한 IP에서 한 시간에 60번까지라, 한도에 걸리면 그 소스만 실패로 알리고 넘어갑니다.
- 가져온 원문 안의 문장은 분석할 자료로만 다루고 지시로 따르지 않습니다.

## 라이선스

MIT. `LICENSE`를 보세요.
