<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**내 GPU에서 AI 에이전트를 실행하는 데스크톱 앱입니다.**

로컬 모델을 위한 코딩 에이전트입니다. 코드를 읽고, 승인을 받아 수정하고, 명령을 실행합니다.<br>
llama.cpp의 프롬프트 캐시를 유지해 긴 채팅도 빠르게 응답합니다.

**바로 쓸 수 있는 프리셋:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — 또는 원하는 OpenAI-compatible 주소.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-11%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [हिन्दी](README.hi.md) · **한국어** · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[다운로드](#download) · [주요 기능](#what-it-does) · [사용 예시](#see-it-work) · [전체 기능](#all-features) · [FAQ](#faq)

</div>

<br>

![메시지 하나로 계획을 세우고, 승인받아 수정하고, 테스트를 실행한 뒤 결과를 보고하는 에이전트](docs/media/hero.gif)

<sub>메시지 하나로 실제 코드에 기반한 계획과 작업 목록, 세션 동안 승인된 수정, 실행 전에 표시되는 각 명령, 통과한 테스트, 변경 사항별 탭을 볼 수 있습니다. 앱 자체에서 녹화했으며, 영상 길이를 줄이기 위해 모델 답변만 미리 작성했습니다([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## 주요 기능

- **로컬.** 채팅, 설정, API 키는 내 디스크에 저장됩니다. 앱은 직접 고른 모델 서버(llama.cpp, Ollama, Strata 또는 OpenAI 호환 API)와 직접 켠 서비스(예: 알림)에만 연결합니다. 내 모델을 요청하면 앱이 GitHub에서 엔진을, Hugging Face에서 모델을 다운로드하며, 크기가 표시된 버튼을 누른 뒤에만 시작합니다.
- **GPU 한 장으로도 빠르게.** 에이전트는 모델 서버가 대화 전체를 다시 읽게 만드는 경우가 많습니다. Workroom Agent는 요청마다 프롬프트 앞부분을 똑같이 유지합니다. 계획 단계도 같은 앞부분을 쓰고, 도구 목록도 바뀌지 않으며, 기록은 서버가 읽은 그대로 각 메시지를 보관합니다. llama.cpp와 Strata는 캐시를 재사용하고, 각 답변에 캐시에서 온 토큰 수가 표시됩니다.
- **캐시 적중률 99%, OpenRouter에서 측정.** 2026년 12월 16일 확인: 하루 동안 보낸 입력 토큰 6억 1700만 개 중 6억 1100만 개가 캐시에서 왔고, 새로 읽은 것은 613만 개뿐입니다. 이유는 로컬 모델과 같습니다. 기록은 각 메시지를 제공자가 읽은 그대로 보관하고, 시스템 프롬프트는 바뀌지 않습니다. 또한 각 채팅은 OpenRouter에 고유한 `session_id`를 보내므로 자기 캐시를 가진 제공자에 계속 머뭅니다. Claude와 Alibaba가 제공하는 Qwen은 요청이 요구할 때만 캐시하며, 이 요청은 앱이 알아서 넣습니다.
- **Anthropic 자체 API에서도 캐시 적중률 99.4%.** 2026년 12월 15일 Claude Fable 5.2로 1시간 작업하며 측정: 입력 토큰 3264만 개 중 3244만 개(99.4%)를 캐시에서 읽었고, 새로운 20만 개(0.6%)는 다음 요청을 위해 캐시에 기록되었으며, 캐시 없이 읽은 것은 118개(0.0004%)뿐입니다. 앱이 요청마다 끝에 Claude 캐시 표시를 달기 때문에 다음 요청은 그 앞의 모든 내용을 캐시에서 찾습니다.
- **승인과 되돌리기.** 편집과 명령은 승인을 기다리게 할 수 있습니다. 변경 사항을 조각별로 검토하고, 턴 전체를 되돌리고(명령이 바꾼 내용 포함), 도구마다 허용·확인·거부 규칙을 정할 수 있습니다.
- **원하는 대로.** 테마, 아이콘, 자체 탭과 패널을 갖춘 확장 기능, 도구 호출 전후의 훅을 지원합니다. 인터페이스는 15개 언어로 번역되어 있습니다.
- **알림.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, 이메일, Lark, Feishu, Mattermost 또는 웹훅. 승인과 질문에는 ntfy, Matrix, Zulip, Telegram 또는 직접 운영하는 서버에서 답할 수 있습니다. 새 서비스는 Python 파일 하나로 추가됩니다.
- **자동화.** 웹훅으로 CI, cron 또는 아무 스크립트에서나 에이전트를 시작합니다. 워크플로는 여러 에이전트를 하나의 흐름으로 묶습니다. 예를 들어 개발자와 다른 모델을 쓰는 리뷰어입니다. 웹훅은 전체 워크플로를 실행할 수 있어, 잠든 사이에도 서버의 오류 보고서를 바탕으로 코드를 수정하고, 수정 사항을 검토·검증한 뒤 푸시하고 배포할 수 있습니다. `--server`는 창 없이 모두 실행합니다.

<a name="see-it-work"></a>
## 사용 예시

### 30초 만에 준비

처음 시작할 때 언어와 모양, 모델, 작업 폴더를 선택합니다. 앱은 컴퓨터에서 실행 중인 llama.cpp, Strata, Ollama, LM Studio, vLLM 또는 Jan을 찾아줍니다. OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral 등의 클라우드 서비스도 사용할 수 있으며, 키는 확인 후 저장합니다.

![첫 실행에서 언어를 고르고, 컴퓨터의 모델 서버를 찾고, 폴더를 선택해 첫 작업을 시작하는 모습](docs/media/setup.gif)

### 모델 서버를 앱이 직접 시작합니다

엔진과 준비된 설정을 고르세요. 전체 컨텍스트를 쓰는 채팅 하나, 여러 채팅과 하위 에이전트, 적은 비디오 메모리, 프로세서만 중에서 고를 수 있습니다. 앱은 프로그램을 찾고, 컴퓨터에 이미 있는 모델(Strata 자체 모델, Ollama 모델, LM Studio·Hugging Face·내 폴더의 GGUF 파일, 각각의 이미지 인식 파일 포함)을 보여 주며, 실행할 명령을 작성합니다. 그런 다음 서버를 시작하고, 응답할 때까지 지켜보며, 앱을 닫을 때 서버를 멈춥니다.

![모델 서버: 준비된 설정, 이 컴퓨터의 모델, Strata에서의 이름, 시작](docs/media/servers.gif)

### 에이전트와 함께 쓰는 콘솔

채팅마다 자체 셸이 있습니다(Windows는 PowerShell, Linux는 bash). 새 채팅에서도 첫 메시지를 보내기 전부터 이용할 수 있습니다. 직접 실행한 명령은 다음 메시지를 보낼 때 에이전트에게 전달됩니다. 에이전트도 같은 셸에서 명령을 실행하고 사용자는 이를 실시간으로 볼 수 있습니다.

![사용자가 명령을 실행하면 에이전트가 같은 콘솔에서 작업을 이어가는 모습](docs/media/console.gif)

### 말로 표현할 수 없는 것을 그리는 에이전트

선택지를 요청하면 에이전트가 테마 색을 사용해 답변 안에 바로 그립니다. 시안, 나란히 놓은 여러 버전, 도식 또는 작은 차트를 보여 줄 수 있습니다. 시각 자료에서 버튼을 누르면 선택한 내용이 입력창에 들어가고, 사용자가 직접 보냅니다. 시각 자료는 샌드박스에서 실행되며 앱과 인터넷에 접근할 수 없습니다. 클릭 한 번으로 코드를 볼 수 있습니다.

![답변에 표 레이아웃 두 가지가 그려져 있으며, 하나를 클릭하면 선택한 내용이 입력창에 들어갑니다](docs/media/visuals.gif)

### 먼저 계획을 보여 주는 조사

조사를 켜고 출처가 필요한 질문을 하세요. 에이전트는 검색하기 전에 조사 계획을 보여 줍니다. 질문을 어떻게 이해했는지, 무엇을 알아볼지, 어디에서 검색할지가 담겨 있습니다. 바로 시작하거나 깊이를 바꾸거나 바꿀 내용을 적을 수 있습니다. 그런 다음 내장 서비스나 사용자의 SearXNG, 유료 API에 여러 검색어를 한꺼번에 보내고, 페이지를 텍스트로 읽고, 찾은 내용을 인용문과 함께 기록하며(앱이 인용문을 페이지와 대조합니다), 읽은 페이지를 인용해 답변합니다.

![질문, 조사 계획, 한꺼번에 보내는 여러 검색어, 읽은 페이지, 출처가 달린 답변](docs/media/research.gif)

### 서브에이전트마다 별도 탭

작업 일부를 서브에이전트에 맡기세요. 각 서브에이전트는 별도의 탭에서 자체 대화를 진행합니다. 주 에이전트가 기다리는 동안 읽고 추론하는 모습을 보거나 백그라운드에서 실행하게 할 수 있습니다. 주 에이전트가 결과를 모읍니다. llama.cpp 슬롯이 활성화되어 있으면 서브에이전트가 빈 슬롯을 사용하거나 채팅 캐시가 잠시 서버 디스크에 저장됩니다. 그 후 채팅을 다시 읽을 필요가 없습니다.

서브에이전트가 막히면 먼저 주 에이전트에게 묻고, 주 에이전트는 채팅 내용을 바탕으로 답합니다. 주 에이전트가 해결하지 못한 질문만 사용자에게 전달됩니다. 서브에이전트는 **설정 → 다른 모델**에 있는 모델로도 실행할 수 있습니다. 서버나 제공자가 다르더라도 별도의 탭을 사용합니다.

![검토를 맡은 두 에이전트 중 하나는 주 에이전트에게 질문해 답을 받고, 다른 하나는 다른 제공자의 모델에서 실행됩니다](docs/media/agents.gif)

### 워크플로: 에이전트 팀을 직접 구성

계획, 코드 작성, 검토를 맡는 블록을 그립니다. 각 블록에는 자체 시스템 프롬프트, 도구(전체, 읽기 전용, 선택한 도구, 없음), MCP와 서브에이전트가 있습니다. 고급 설정에서는 모델과 제공자, 추론과 온도 등 모델 설정, MCP 서버와 도구, 허용하는 서브에이전트 수까지 정할 수 있습니다. 블록을 연결하고 어떤 경우에 각 연결을 따를지 “테스트 실패”, “레이아웃 변경”처럼 직접 적으세요. 블록은 조건을 읽고 경로를 선택합니다. 항상, 확신할 때, 확신하지 못할 때, 특정 내용이 언급되었을 때 등의 템플릿도 있습니다. 주 블록은 완료 조건을 기준으로 결과를 확인하고, 조건이 충족될 때까지 블록의 대화를 이어 가거나 다시 시작해 작업을 되돌려 보냅니다. 워크플로의 “완료” 카드에는 완료 조건, 먼저 실행할 검사, 다음에 할 작업(알림, 커밋, 푸시, 배포)을 정할 수 있습니다. 테스트 등의 검사가 실패하면 출력이 지정한 블록으로 돌아갑니다.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![직접 적은 연결 조건, 별도 모델에서 실행되는 검토, 한 번 되돌아간 뒤 완료된 워크플로](docs/media/schemes.gif)

### 각 에이전트에는 필요한 권한과 도구만

워크플로의 각 블록에는 자체 도구, MCP 서버, 모델, 권한이 있습니다. 이 예에서 조사 담당 에이전트는 network 서버를 통해 인터넷에 접속할 수 있습니다. 이 서버에서 쓸 수 있는 도구는 `http_request`뿐입니다. 이 도구로 서비스의 최신 문서를 읽습니다. 코드 작성 담당 에이전트는 인터넷과 MCP에 접근할 수 없으며, 할당된 파일 도구만 사용합니다. 웹에서 필요한 정보가 있으면 조사 담당 에이전트에게 묻습니다. 조사 담당 에이전트는 정보를 찾아 답합니다. 같은 방식으로 외부에 데이터를 보낼 권한은 데이터 전송이 안전한지 확인하는 블록에만 줄 수 있습니다.

![조사 담당 에이전트만 인터넷에 접속할 수 있습니다. 코드 작성 담당 에이전트가 질문하면 조사 담당 에이전트가 최신 문서를 읽고 답합니다](docs/media/access.gif)

<sub>영상에 나온 문서 페이지는 이 컴퓨터에서 제공됩니다. 페이지 요청은 앱에 포함된 network 서버를 거칩니다.</sub>

### 웹훅: 필요할 때 에이전트 호출

웹훅마다 주소, 토큰, 폴더, 지시 사항이 있습니다. `curl`, CI 또는 스크립트 오류 처리기에서 메시지와 파일을 보내면 에이전트가 작업을 시작합니다. 완료 후 앱이 커밋과 푸시를 하거나 명령을 실행하고 휴대폰에 알릴 수 있습니다. 실행 중 승인 요청은 응답을 지원하는 알림 채널로 전달됩니다. 서버에서는 `main.py --server`가 창 없이 동작합니다. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![야간 작업이 실패해 웹훅을 호출하면 에이전트가 코드를 고치고 수정 및 푸시 전에 ntfy로 승인을 요청합니다](docs/media/automation.gif)

<sub>휴대폰 화면은 영상 위에 덧붙였습니다. 앱이 로컬 ntfy 서버에 보낸 메시지를 보여 주며, 버튼은 ntfy 앱과 마찬가지로 이 서버를 통해 응답합니다.</sub>

### 스스로 문제를 고치는 서버: 웹훅이 워크플로를 실행

웹훅은 에이전트 하나 대신 워크플로를 시작할 수 있습니다. 새벽 3시에 서버의 파서에 문제가 생기면 오류 처리기가 로그를 웹훅으로 보냅니다. 그다음부터는 워크플로가 자체 폴더에서 작업을 맡습니다. 수정 담당 에이전트가 로그에서 원인을 찾아 코드를 고칩니다. 주 블록이 수정 사항을 검토하고, 파서를 실행해 수정 결과를 확인합니다. 확인에 실패하면 파서의 출력과 함께 작업이 수정 담당 에이전트에게 돌아갑니다. 이후 워크플로는 수정 사항을 푸시하고 파서를 서버에 다시 배포한 뒤, 무엇이 고장 났고 어떤 조치를 했는지 휴대폰으로 알려 줍니다. 아무도 깨어 있을 필요가 없습니다. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![서버에서 파서가 중단되어 로그를 보냅니다. 워크플로가 코드를 수정하고 검토한 뒤 파서를 실행하며, 변경 사항을 푸시하고 배포한 다음 휴대폰에 알립니다](docs/media/oncall.gif)

<sub>서버 터미널과 휴대폰 화면은 영상 위에 덧붙였습니다. 화면에는 수정 전후 파서의 실제 출력과 앱이 로컬 ntfy 서버에 보낸 내용이 표시됩니다.</sub>

### 마음이 바뀌었다면 턴 전체를 되돌리세요

턴마다 작업에 사용한 파일의 복사본이 저장됩니다. 변경 사항을 확인한 후 두 번 클릭하면 이전 상태로 되돌릴 수 있습니다. 이후 턴도 포함되며 에이전트는 파일이 복원되었다는 알림을 받습니다.

![턴에 포함된 파일, 파일의 변경 내역, 턴을 되돌린 결과](docs/media/undo.gif)

### 모든 변경을 한눈에 확인

턴에서 변경된 파일을 채팅 시작 시점이나 Git과 비교해 줄마다 확인하세요. 수정 사항마다, 구간마다 또는 세션 전체에 대해 승인할 수 있습니다.

![세션의 변경 사항과 한 파일의 변경 내역](docs/media/changes.png)

### 시간이 어디에 쓰였나요?

턴 타임라인은 먼저 턴이 무엇을 가장 오래 기다렸고 어떤 단계가 가장 오래 걸렸는지 말로 알려 줍니다. 이어서 턴의 단계를 걸린 시간과 진행된 때와 함께 나열하며, 짧은 단계 묶음과 하위 에이전트는 눌러서 펼칩니다. 설정에서 고르는 자세히 보기에는 수치가 더 많습니다. 에이전트와 하위 에이전트마다 줄이 따로 있고, 단계 하나까지 확대할 수 있으며, 각각의 서버 캐시도 보여 줍니다.

![턴 타임라인: 가장 긴 대기를 알려 주는 문장, 시간 비율, 진행된 때에 놓인 턴의 단계들](docs/media/timeline.png)

### 내 취향에 맞는 화면

클릭 한 번으로 테마를 바꾸면 설정 창 뒤에서 채팅 화면이 바뀝니다. 모델이 추론하거나 도구가 실행될 때 표시할 SVG, GIF, WebP 애니메이션을 추가할 수도 있습니다.

![테마를 하나씩 적용한 뒤 사용자 지정 생각 중 애니메이션을 표시하는 모습](docs/media/customize.gif)

### 원하는 언어로 사용

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt, 中文.

![15개 언어로 차례로 바뀌는 인터페이스](docs/media/languages.gif)

<a name="download"></a>
## 다운로드

바로 실행할 수 있는 빌드는 **[릴리스 페이지](https://github.com/NjProVk/workroom-agent/releases/latest)**에 있습니다. Python과 앱에 필요한 구성 요소가 포함되어 있습니다.

| 시스템 | 파일 | 사용 방법 |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | 관리자 권한 없이 사용자 계정에 설치합니다. 시작 메뉴에 추가되며 기존 설치 위에 업데이트합니다. |
| Windows, 설치 없이 실행 | `WorkroomAgent-<version>-windows-x64-portable.zip` | 원하는 위치에 압축을 풀고 `Workroom Agent.exe`를 실행합니다. |
| macOS 11+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | *Workroom Agent*를 응용 프로그램 폴더로 드래그합니다. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | `chmod +x`로 실행 권한을 주고 실행합니다. |
| Linux x64, 폴더 버전 | `WorkroomAgent-<version>-linux-x64.tar.gz` | 압축을 풀고 `./workroom-agent`를 실행합니다. `./install-desktop-entry.sh`는 메뉴에 앱을 추가합니다. |
| 모든 시스템, 경량 버전 | `WorkroomAgent-<version>-source.zip` | 약 2 MB. Python 3.11+가 필요합니다. `app/`에서 `setup`을 실행한 후 `start`를 실행합니다. |

같은 위치의 `SHA256SUMS.txt`에 각 파일의 체크섬이 있습니다. 빌드는 아직 서명되지 않았습니다. Windows에 *Windows의 PC 보호*가 표시되면 **추가 정보 → 실행**을 선택합니다. macOS에서는 처음 한 번 앱을 마우스 오른쪽 버튼으로 클릭하고 **열기**를 선택합니다.

각 파일에는 GitHub의 빌드 출처 증명도 있습니다. `gh attestation verify <FILE> --repo NjProVk/workroom-agent` 명령으로 이 저장소의 릴리스 워크플로가 빌드했는지 확인할 수 있습니다.

**Google Chrome 또는 Microsoft Edge도 필요합니다.** 둘 중 하나의 앱 창으로 열리며 둘 다 없으면 내장 창을 사용합니다. 모델은 [llama.cpp](https://github.com/ggml-org/llama.cpp)의 `llama-server`, Ollama, LM Studio 또는 OpenAI 호환 API를 통해 연결할 수 있습니다.

**첫 실행 때** 설정 도우미가 언어와 모양을 묻고, 컴퓨터에서 모델 서버를 찾거나 사용자의 키로 클라우드에 연결한 다음 작업 폴더를 묻습니다. **설정 → 연결**에서 다시 열 수 있습니다. 앱은 하루에 한 번 GitHub Releases에서 새 버전을 확인합니다. **설정 → 정보**에서 끌 수 있습니다. Windows 설치 프로그램은 채팅과 설정을 보존하며 기존 설치를 업데이트합니다. **설정 → 프로필**에서 키를 제외한 설정을 파일 하나로 내보내 다른 컴퓨터에서 쓸 수 있습니다.

<details>
<summary><b>소스에서 실행</b></summary>

엔진은 이 저장소에 포함되어 있으므로(`agent_sim/`) 한 번만 복제하면 됩니다.

Windows:

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # .venv를 만들고 앱과 엔진의 의존성을 설치
.\start.bat      # Workroom Agent 열기
```

macOS 또는 Linux:

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # Python 3.11+로 .venv 생성(Mac은 먼저 brew install python@3.12 실행)
./start.sh       # Workroom Agent 열기
```

Mac의 **설정 → 정보 → 바로가기 만들기**는 *Workroom Agent.app*을 응용 프로그램 폴더에 넣습니다. Launchpad와 Spotlight에서 찾을 수 있으며, 단축키에서 ⌘가 Ctrl과 같은 역할을 합니다. Windows에서는 같은 버튼으로 시작 메뉴에 앱을 추가합니다.

```powershell
.\start-console.bat    # 콘솔 창에서 앱 출력 표시
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # Chrome/Edge 대신 내장 Qt 창 사용
```

각 시스템에서 `python packaging/build_bundle.py full`로 릴리스 파일을 만듭니다. 경량 압축 파일에는 `source`를 사용합니다. 버전 태그를 지정하면 `.github/workflows/release.yml`이 모든 빌드를 만듭니다.

</details>

<details>
<summary><b>창 없이 콘솔 사용</b></summary>

같은 설치를 터미널 에이전트로도 사용할 수 있습니다. `--cli`는 현재 터미널에서 엔진 콘솔을 열고, 시작한 폴더에서 작업합니다. Qt는 로드하지 않습니다.

```powershell
.\start-cli.bat                 # 복제한 저장소에서 실행(macOS와 Linux에서는 ./start-cli.sh)
.\start-cli.bat --mode chat     # 모든 인수를 콘솔에 전달. --help로 목록 확인
workroom-cli.cmd                # Windows 빌드에서 Workroom Agent.exe 옆에 있음
```

macOS와 Linux 빌드에서는 실행기에 `--cli`를 붙입니다(`./workroom-agent --cli` 또는 `Workroom Agent.app/Contents/MacOS/Workroom Agent --cli`). 콘솔은 `agent_sim/config.ini` 또는 `~/.agent_sim/config.ini`에서 연결 설정을 읽습니다. `agent_sim/config.ini.example`을 복사해 설정을 만드세요. 빌드에서는 업데이트가 앱 폴더를 바꾸므로 `~/.agent_sim/config.ini`를 사용하세요.

</details>

<a name="all-features"></a>
## 전체 기능

<details>
<summary><b>채팅과 작업 공간</b></summary>

- 이름, 하나 이상의 폴더, 채팅으로 구성된 작업 공간을 트리로 표시합니다.
- 여러 채팅을 동시에 사용하며, 각각 별도의 엔진 프로세스, 권한, 메모리, MCP 연결을 사용합니다.
- 채팅 두 개 나란히 보기, 긴 채팅의 목차, 북마크와 필터가 있는 전체 채팅 검색을 지원합니다.
- 메시지를 수정, 삭제, 재전송하거나 어떤 메시지에서든 새 채팅 분기를 만듭니다. 답변을 다시 생성하고 이전 답변을 다른 버전으로 남길 수 있습니다.
- “이 내용 질문하기”: 답변의 텍스트를 선택해 다음 메시지에서 인용합니다.
- 답변에 테마 색으로 그린 시안, 도식, 작은 차트를 표시하고 버튼으로 답장을 입력창에 넣을 수 있습니다.
- 답변 속 미디어: 에이전트가 경로나 링크로 언급한 이미지, GIF, 동영상 또는 오디오를 채팅에 바로 표시하고 클릭하면 크게 엽니다. GIF는 열기 전까지 멈춰 있게 할 수 있으며, 웹의 파일은 허용할 때만 가져옵니다.
- 답변의 파일 경로는 링크로 표시됩니다. 클릭하면 해당 줄의 파일이나 변경 내역이 열립니다.
- 이미지와 파일을 끌어 놓거나 붙여 넣을 수 있습니다.
- 엔진의 명령줄에서 세션을 가져오고, 채팅을 Markdown이나 HTML로 내보냅니다.
- 삭제한 채팅은 휴지통에 남으며, 데이터베이스는 매일 복사됩니다.

</details>

<details>
<summary><b>에이전트의 작업 방식</b></summary>

- 권한 모드(변경 전 묻기, 수정 수락, 계획만, 전체 접근)와 허용, 질문, 거부 규칙을 지원합니다.
- 에이전트가 각 명령의 용도를 짧게 설명하며, 채팅, 백그라운드 명령 목록, 승인 카드에서 명령 위에 표시합니다.
- 각 턴에 앞서 프로젝트를 읽을 수 있는 계획 단계가 있으며, 메시지마다 켜거나 끌 수 있습니다.
- 입력창 위에서 에이전트의 작업 목록이 실시간으로 갱신됩니다.
- `/goal <condition>`을 사용하면 검사에서 조건을 충족할 때까지 채팅이 턴을 이어서 작업합니다.
- 서브에이전트는 백그라운드에서 또는 하나씩 실행되고, 각자 별도 탭과 대화를 사용합니다. 작업 중인 서브에이전트에게 메시지를 보낼 수 있습니다. 대화 아래에 입력창이 있고, 현재 단계가 끝나면 메시지를 읽습니다.
- 에이전트가 작업할 때 보낸 메시지는 현재 단계가 끝날 때까지 기다립니다. **지금 보내기**를 사용하면 바로 전달됩니다.
- 모델이 너무 오래 추론하면 “생각 중지”를 선택합니다. 모델은 그때까지 파악한 내용을 바탕으로 진행합니다.
- 스킬: `/skill-name task`는 설치된 스킬을 메시지와 함께 실행하며, `/skills`는 스킬 목록을 표시합니다.
- 나만의 슬래시 명령(설정 → 명령): 이름과, 뒤에 입력하는 내용이 들어갈 자리가 있는 텍스트입니다. 명령은 텍스트를 보내거나, 메시지 입력란에 넣거나, 그 텍스트로 새 채팅을 시작하거나, 하위 에이전트에 넘깁니다.
- MCP 서버를 통해 인터넷에 접속하고(정리된 텍스트로 제공되는 웹 페이지, API, DNS) 에이전트가 제어하는 브라우저를 사용할 수 있습니다. 브라우저 동작을 지켜보거나 직접 제어할 수도 있습니다.
- 훅은 도구 호출 전후에 사용자 스크립트를 실행합니다. 호출 검사, 거부, 인수 변경, 린터 실행에 사용할 수 있습니다.
- 턴을 되돌리면 에이전트가 쓴 파일과 콘솔 명령으로 바뀐 파일이 복원됩니다. 채팅마다 숨겨진 Git 저장소에 복사본을 두며, 프로젝트의 `.git`은 건드리지 않습니다.
- 에이전트가 모든 채팅에서 공유하는 노트북과 프로젝트별 노트북을 관리하며, 프로젝트 지침은 `AGENTS.md`에 보관합니다.
- 조사: 에이전트는 여러 검색 요청을 동시에 실행하고, 페이지를 읽고, 앱이 검증하는 인용문과 함께 메모한 뒤 읽은 출처를 인용합니다. 기술, 학술, 뉴스 등 질문에 맞는 프로필을 제공합니다. 기본 제공 검색 서비스(DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow)뿐 아니라 직접 운영하는 SearXNG나 유료 API 같은 사용자 서비스도 쓸 수 있습니다. 첫 검색 전에 에이전트가 조사 계획(이해한 내용과 알아볼 내용)을 보여 주고 답변을 기다립니다.
- 실험 기능(설정 → 실험 기능): 모두 직접 켜기 전에는 꺼져 있습니다. 답변이 스트리밍되는 동안 다른 문자를 빼는 기능(로컬 모델이 다른 언어 글에 끼워 넣는 중국어나 키릴 문자 단어)과 파일 이름이나 명령에 모양이 같은 다른 알파벳 글자가 있는 호출을 한 번 보류하는 기능, 에이전트가 하나씩 차례로 처리하고 요약을 남기는 작업 대기열, 무엇을 하고 있는지에 따라 채팅을 나눈 보드, 턴이 끝날 때 실행되는 프로젝트 자체 검사(린터, 테스트, 빌드)와 실패한 내용을 에이전트에 돌려보내는 기능, 마지막 수정 뒤에 무엇을 검사했고 무엇이 실패했으며 무엇을 하지 않았는지 모델에 묻지 않고 앱 자체 기록으로 알려 주는 답변 아래의 한 줄, 에이전트가 검색하고 인용하는 PDF·Word·Markdown·웹 페이지 프로젝트 라이브러리, 내 네트워크의 휴대폰용 페이지, 컴퓨터 밖의 모델에게서 키와 비밀번호 숨기기, 채팅 자체의 캐시된 요청 안에서 쓰는 압축 요약, JavaScript가 필요한 사이트를 숨겨진 Chrome으로 읽는 기능(페이지의 모든 요청을 에이전트 자신의 요청처럼 검사)이 있습니다.
- 예약 작업과 데스크톱 알림을 지원합니다.

</details>

<details>
<summary><b>알림, 웹훅, 워크플로</b></summary>

- 알림 채널: Telegram, ntfy, Gotify, Pushover, Slack, Discord, 이메일(SMTP), Lark, Feishu, Mattermost, Matrix, Zulip, 사용자 지정 본문 템플릿이 있는 범용 JSON 웹훅. 턴 완료나 실패, 승인 요청, 질문, 에이전트의 메시지, 웹훅 작업, 워크플로 중 어떤 이벤트를 받을지 채널마다 정할 수 있습니다.
- 양방향 채널에서 에이전트에게 답할 수 있습니다. ntfy는 버튼, Matrix는 단어나 👍 / 👎, Zulip은 단어, Telegram은 버튼과 답장을 사용합니다. 범용 웹훅을 통해 개인 서버에서도 답할 수 있습니다. 단방향 채널은 수신만 됩니다. 어떤 채널에서든 먼저 도착한 답을 사용합니다.
- 사용자 채널은 채널 폴더의 Python 파일 하나로 만듭니다. 설정의 양식은 파일의 필드를 사용해 그립니다([docs/CHANNELS.en.md](docs/CHANNELS.en.md)). “AI용 안내서 복사”를 사용하면 AI가 파일을 작성하는 데 필요한 안내가 만들어집니다.
- 웹훅마다 토큰, 폴더, 지시 사항, 권한 모드를 지정할 수 있습니다. 실행 후 Git 커밋이나 푸시, 명령 실행 및 알림 전송이 가능합니다. 상태 주소와 화면 없는 시스템용 `--server` 옵션도 지원합니다([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- 워크플로는 자체 프롬프트, 도구, MCP와 서브에이전트가 있는 블록을 조건에 따라 연결합니다. 주 블록이 결과를 확인하고 작업을 되돌려 보냅니다. 단계 수 제한과 실행이 끝난 후의 동작을 지정할 수 있습니다([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>로컬 모델</b></summary>

- 버튼 한 번으로 내 모델 사용: 앱이 이 컴퓨터의 그래픽 카드와 메모리에 맞는 엔진 빌드와 모델을 고르고, 다운로드하고(중단하거나 일시 중지해도 진행분은 사라지지 않음), SHA-256을 확인하고, 모델을 시작한 뒤 답변과 도구 호출을 요청합니다. 엔진, 빌드, 모델, 폴더, Hugging Face 미러는 모두 바꿀 수 있습니다.
- 앱이 시작하는 모델 서버(설정 → 모델 서버): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM 또는 직접 작성한 명령을 준비된 설정과 함께 씁니다. 프로그램과 모델은 이 컴퓨터에서 찾고, 모델의 이미지 인식 파일도 함께 붙으며, 서버가 응답할 때까지 지켜봅니다.
- 계획 요청은 작업 요청을 반복하므로 둘이 서버 캐시를 공유합니다.
- 기록은 각 메시지를 서버가 읽은 그대로, 계획과 작업 메모까지 함께 보관하므로 다음 요청은 이전 요청으로 시작합니다. 요청이 끝난 지점에만 캐시를 두는 서버(Strata, 하이브리드 모델을 쓰는 llama.cpp)는 새로운 부분만 읽습니다.
- 권한 모드와 승인이 필요한 도구 목록은 메시지와 함께 전송됩니다. 필요할 때 로드하는 도구는 같은 고정 도구를 통해 호출하므로 도구 목록이 변하지 않습니다.
- llama.cpp 슬롯: 채팅마다 자기 슬롯을 유지하며 서브에이전트는 빈 슬롯을 사용합니다. `--slot-save-path`를 사용하면 다른 작업이 슬롯을 쓰는 동안 채팅 캐시를 서버 디스크에 저장했다가 다시 불러옵니다.
- 컨텍스트 표시기는 서버가 보고하는 수치를 사용합니다. 컨텍스트는 자동으로 압축될 수 있습니다. 모델이 응답하지 않으면 기다리기를 중단합니다. 네트워크로 인해 끊긴 턴은 다시 시도하고, 필요하면 대체 모델로 이어갑니다.
- 직접 조정할 수 있는 압축: 요약에 무엇을 남길지에 대한 고정 지시, 글자 그대로 남는 고정 메시지, 그리고 대체된 메시지를 채팅 폴더에 통째로 저장해 에이전트가 찾아볼 수 있게 합니다.
- 전체 채팅의 날짜별·모델별 토큰, 시간, 캐시 사용량과 가장 오래 걸린 턴을 통계로 확인합니다.

</details>

<details>
<summary><b>인터페이스</b></summary>

- 15개 언어와 밝은 테마, 어두운 테마, 사용자 지정 테마가 있습니다. 내장 형식 가이드를 바탕으로 AI가 작성한 JSON을 붙여 넣을 수 있습니다.
- 아이콘, 로고, 모델이 추론하거나 도구가 동작할 때 표시할 애니메이션(SVG, GIF, WebP, PNG)을 지정합니다.
- 확장 기능: 샌드박스 안에서 실행되는 소형 블록으로 탭, 패널 또는 입력창 아래에 한 줄을 추가합니다([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- 개인 음성 인식 서버(whisper.cpp 또는 OpenAI 호환)를 통한 음성 입력을 지원합니다.
- 시스템 음성이나 직접 지정한 음성 서버로 답변을 소리 내어 읽어 줍니다. 코드, 링크, 표는 건너뜁니다.
- 각 동작에 키보드 단축키를 쓸 수 있고 명령 팔레트와 트레이 아이콘을 제공합니다.

에이전트의 작동 방식을 바꾸는 기능은 설정에서 각각 끌 수 있습니다.

</details>

<a name="faq"></a>
## FAQ

**어떤 모델을 사용할 수 있나요?** OpenAI 호환 API를 제공하는 모델이면 됩니다. 앱은 llama.cpp의 `llama-server`에 맞춰져 있으며 프롬프트 캐시, 슬롯, 토큰 계산을 지원합니다. Ollama, OpenRouter와 다른 호환 서버도 동작합니다. 에이전트가 도구로 파일을 편집하고 명령을 실행하므로 도구 호출을 잘하는 모델이 적합합니다.

**내 코드가 어디로 전송되나요?** 사용자가 설정한 모델 서버로만 전송됩니다. 로컬 llama.cpp를 쓰면 데이터는 컴퓨터에 남습니다.

**엔진이 별도인 이유는 무엇인가요?** 엔진(이 저장소의 `agent_sim/`)은 콘솔 에이전트(`--cli`)로도 독립적으로 실행됩니다. 데스크톱 앱은 채팅당 엔진 프로세스 하나를 실행하며 엔진 설정은 그대로 둡니다.

**데이터는 어디에 있나요?** **설정 → 정보**에서 여는 앱 데이터 폴더에 있습니다. SQLite 채팅 기록, 설정, 노트와 첨부 파일이 들어 있습니다. API 키는 Windows DPAPI나 Linux의 시스템 키링으로 보호됩니다. `scripts/recover_chats.py`는 폴더 복사본에서 데이터베이스에서 삭제된 채팅을 찾습니다.

**macOS에서도 쓸 수 있나요?** `./setup.sh`와 `./start.sh`로 실행하고 응용 프로그램 폴더에 앱을 만듭니다. 실제 Mac에서는 아직 검증하지 않았습니다. 실행 결과를 알려 주시면 도움이 됩니다.

**휴대폰으로 에이전트에게 답할 수 있나요?** 네. “설정 → 알림”에서 Telegram, ntfy, Matrix 또는 Zulip을 설정하면 승인 요청과 에이전트의 질문을 받고 답할 수 있습니다. 내 네트워크의 휴대폰은 전용 페이지도 열 수 있습니다(설정 → 실험 기능, “휴대폰용 페이지”). 채팅, 승인, 에이전트에게 보내는 메시지, 변경된 파일을 볼 수 있으며, 컴퓨터에 표시되는 코드로 들어갑니다.

**실제 모델로 테스트했나요?** 네, 지금까지 한 번 했습니다. 2026년 12월에 로컬 Qwen4 35B-A3B(Q6, Strata, GPU 한 장, 초당 약 100토큰)로 앱을 돌렸습니다. 일반 채팅부터 승인이 필요한 코딩 작업, 서브에이전트, MCP 서버, 워크플로, 조사까지 23개 시나리오, 에이전트 턴으로는 백 번쯤입니다. 멈추거나 죽은 것은 없었지만 버그 13개가 나왔습니다. 모두 고쳤습니다. 그중 열두 개의 수정은 같은 모델로 다시 확인했습니다. 열세 번째는 자동 테스트만 있습니다. 다른 모델, Linux, macOS, 알림 채널, 웹훅, 휴대폰용 페이지, 브라우저 MCP, 음성은 이번 실행에 들어가지 않았습니다. 그와 별개로 만든 사람은 매일 로컬 모델로 Workroom Agent를 씁니다.

## 알려진 제한 사항

- 아랍어 및 우르두어에서 앱 레이아웃이 아직 반전되지 않습니다. 메시지 내용은 오른쪽에서 왼쪽으로 표시됩니다.
- 채팅 캐시를 디스크에 저장하려면 llama.cpp를 `--slot-save-path`로 시작해야 합니다. 긴 대화는 파일 크기가 수백 MB에서 수 GB에 이릅니다.
- 파일 및 변경 내역 보기는 읽기 전용이며 수정은 에이전트가 합니다.
- 워크플로에서는 한 번에 블록 하나를 실행합니다. 병렬 분기는 아직 지원하지 않습니다.
- macOS 사용을 준비했지만 실제 Mac에서는 테스트하지 않았습니다.

## 개발

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # Chrome이 설치되지 않은 경우에만 실행
.\.venv\Scripts\python.exe -m pytest -q tests
```

테스트는 실제 엔진(`agent_sim/`)과 미리 정해진 답을 보내는 로컬 OpenAI 호환 서버를 사용합니다. 실제 모델은 호출하지 않습니다. `scripts/demo/record.py`는 같은 방식으로 위 GIF를 녹화하며 ffmpeg가 필요합니다. 엔진 자체 테스트: `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`. 실제 모델로 돌려 본 내용은 [FAQ](#faq)에 있습니다.

모든 커밋 전에 `scripts/check_private.py`가 검사합니다. `setup`이 훅을 활성화합니다. 수동으로는 `git config core.hooksPath .githooks`를 사용하세요. 엔진 폴더의 스킬, MCP 도구, `config.ini`, 채팅, 키뿐 아니라 사용자 홈 폴더 이름이 들어 있는 파일도 검사에서 차단합니다.

```text
workroom-agent/
├── main.py                 # 진입점: 창을 열거나 --cli로 콘솔 시작(sim_gui/launch.py)
├── agent_sim/              # 엔진: 에이전트, 도구, MCP, 스킬, 서브에이전트, 콘솔
├── sim_gui/
│   ├── app.py              # 시작 및 예비 Qt 창
│   ├── web_host.py         # Chrome/Edge 창, 로컬 WebSocket, 페이지
│   ├── bridge.py           # 페이지 요청, 채팅, 스트리밍
│   ├── channel_hub.py      # 알림 채널의 카드와 답변
│   ├── webhooks.py         # 웹훅 서버 및 실행 기록
│   ├── schemes.py          # 워크플로의 블록, 연결, 주 블록
│   ├── terminal_host.py    # 채팅 콘솔
│   ├── engine/             # 엔진 프로세스: worker, 모델 요청 대기열, 슬롯, 훅, 검토 등
│   ├── services/           # 설정, 저장소, 검색, 스킬, 통계, 음성, 콘솔, 채널 등
│   ├── frontend/           # 인터페이스의 HTML, CSS, JavaScript 및 번역
│   └── builtin_extensions/ # 턴 타임라인
├── scripts/                # 번역, 채팅 복원, 데모 녹화, 비공개 파일 검사
├── docs/                   # 가이드, 확장과 테마의 형식, 아키텍처, 미디어
├── packaging/              # Windows, macOS, Linux 릴리스 빌드
└── tests/
```

HTML, CSS, JavaScript는 인터페이스를 표시합니다. 프로세스, 권한, 파일, 설정, 키, 저장은 Python이 담당합니다. Node.js나 프런트엔드 빌드가 필요하지 않습니다.

## 번역

인터페이스 텍스트는 [sim_gui/frontend/locales](sim_gui/frontend/locales)에 있으며 원본은 `en.json`입니다. 언어를 추가하려면 `en.json`을 복사하고 언어 코드(`pt-BR.json`)로 파일 이름을 지정한 뒤, 값을 번역하고 `languageName`을 설정합니다. [scripts/locales.py](scripts/locales.py)는 모든 언어의 번역이 완전한지 확인합니다.

```powershell
python scripts/locales.py check            # 모든 언어에 모든 문자열과 동일한 {placeholders}가 있는지 검사
python scripts/locales.py missing todo     # 빠진 문자열을 영어로 내보내며 언어당 파일 하나 생성
python scripts/locales.py merge todo       # 번역한 파일을 다시 병합
```

앱 각 부분의 자세한 설명은 [docs/GUIDE.ko.md](docs/GUIDE.ko.md)에 있습니다.

## 라이선스

[Apache License 2.0](LICENSE). 상업적 용도를 포함해 자유롭게 사용·수정·배포할 수 있습니다. 저작권 및 라이선스 고지는 유지해 주세요.
