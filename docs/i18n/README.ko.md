<p align="center">
  <img src="../images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1: 오픈소스 데스크톱 AI 컴패니언 및 어시스턴트 (모듈형 Live2D와 의상 시스템)" width="100%" />
</p>

<p align="center">
  <a href="../../README.md">English</a> &middot;
  <a href="README.ja.md">日本語</a> &middot;
  <a href="README.zh-CN.md">简体中文</a> &middot;
  <strong>한국어</strong> &middot;
  <a href="README.ms.md">Bahasa Melayu</a> &middot;
  <a href="README.es.md">Español</a> &middot;
  <a href="README.pt-BR.md">Português (BR)</a> &middot;
  <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/ko/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: 오픈소스 AI 컴패니언 & 데스크톱 어시스턴트 (슈타인즈 게이트 0)

> **Windows, macOS, Linux용 무료 오픈소스 AI 컴패니언이자 데스크톱 어시스턴트.** 대화하고, 아이디어를 나누고, PDF를 읽고, 웹을 검색하고, 유튜브를 함께 보거나, 나를 진짜로 기억해 주는 생동감 넘치는 Live2D AI와 편하게 쉬어가세요.

시중의 많은 컴패니언 앱은 정적인 이미지, 얕은 기억, 월 구독료만 붙은 가벼운 롤플레이 래퍼에 불과합니다. **Amadeus-L**은 기존 컴패니언 앱과 채팅 앱을 일상적인 실전 능력과 깊이 면에서 뛰어넘도록 설계되었으며, 무료이자 프라이빗하게 온전히 내 손안에서 실행됩니다.

그녀의 성격과 말투는 《*슈타인즈 게이트 0*》에서 충실히 재구성되었으며(마키세 크리스와 구별되는 독립된 존재), 애니메이션을 모르더라도 바로 즐길 수 있는 명석하고 사려 깊은 데스크톱 AI 파트너입니다. 저 스스로 매일 직접 개발하고 사용하고 있습니다.

<p align="center">
  <img src="../images/live2d-outfits-showcase.png" alt="Amadeus-L 모듈형 Live2D 의상 시스템: Holly in Merlot 크리스마스 의상, 단추 채운 백의, 열린 백의, 브라운 재킷" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../images/screenshot-holly-outfit.png" alt="v3.7.1 Holly in Merlot 크리스마스 의상의 Live2D, 이중 언어 대화, 그녀의 속마음" /><br />
      <sub><strong>Live2D &amp; 그녀의 속마음</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-touch-menu.png" alt="열린 백의와 퀵/홀드 터치 메뉴, 자연스러운 반응" /><br />
      <sub><strong>퀵/홀드 터치 메뉴 &amp; 자연 반응</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-youtube-docs.png" alt="브라운 재킷과 YouTube Watch Memory, PDF 문서 읽기, 출처 표시" /><br />
      <sub><strong>YouTube Watch Memory &amp; PDF 데스크</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>빠른 설치 (Windows &middot; macOS &middot; Linux)</h2></summary>

단 하나의 설치 프로그램으로 Live2D 인터페이스, GPT-SoVITS 음성, 자체 로컬 기억 엔진, YouTube 시청용 `yt-dlp`, 선택형 오프라인 로컬 AI(`llama.cpp`)를 한 폴더에 자동 설치합니다.

### Windows (10 / 11)

[**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat)을 다운로드해 더블클릭하거나 PowerShell에 아래 명령을 붙여넣으세요:

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon & Intel, `sudo` 불필요)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 & Debian 12, `sudo` 불필요)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**설치 팁:**
- **Windows SmartScreen / 백신:** `Install Amadeus.bat` 실행 시 **추가 정보 → 실행**을 클릭하거나 위 PowerShell 한 줄을 사용하세요.
- **설치 폴더 지정:** PowerShell 명령 뒤에 `-InstallDir "D:\Amadeus"`를 추가하세요.
- **실행 및 업데이트:** `start_windows.bat`(macOS는 `start_macos.command`, Linux는 `start_linux.sh`)로 실행하고, 업데이트는 **설정 → 시스템** 또는 `Update Amadeus.bat`에서 진행합니다(직접 수정한 파일은 `my-edits` 폴더에 안전하게 보존됩니다).
- **클라우드 / 자체 서버:** **설정 → 연결**에서 제공자나 서버를 고르고 **테스트**를 눌러 저장하세요.
- **특정 버전 고정 및 수동 설치:** 모든 [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases)에 버전 고정 설치 파일이 있으며, 단계별 가이드는 [docs/manual-installation.md](../manual-installation.md)에서 확인할 수 있습니다.

</details>

## Amadeus-L 한눈에 보기

| 항목 | 상세 |
|---|---|
| **분류** | 오픈소스 데스크톱 AI 컴패니언 & 어시스턴트 (《슈타인즈 게이트 0》 아마데우스, 입문자도 바로 사용 가능) |
| **플랫폼** | Windows 10/11, macOS (Apple Silicon & Intel), Linux (Ubuntu 22.04/24.04, Debian 12) |
| **오프라인 로컬 AI** | `llama.cpp` 내장 Gemma 4 (6 GB+ GPU 또는 16 GB+ Apple Silicon) + Ollama, LM Studio, vLLM, Basalt, Strata |
| **클라우드 연결** | Google Gemini & Vertex AI (네이티브 API), OpenRouter, OpenAI, ChatGPT Plus/Pro 로그인, DeepSeek, Groq |
| **기억 엔진** | 자체 12계층 로컬 기억 + 맞춤형 하이브리드 의미 회상 + 선택형 로컬 파일 검증 ([자세히 보기](https://cmh95209.github.io/Amadeus-L/memory/)) |
| **아바타 & 음성** | 모듈형 Live2D (4가지 의상, 34+ 음성 연동 애니메이션) + 로컬 GPT-SoVITS 5개국어 음성, 17개 UI 언어 |
| **일상 도구** | YouTube Watch Memory, PDF/Word/사진/영상 데스크, 월별 갤러리, 의미 검색, 출처 표시 웹 검색 & 날씨 |
| **프라이버시 & 라이선스** | 100% 로컬 SQLite 저장 (Tailscale 모바일 원격 접속 지원), GNU AGPL-3.0 무료 오픈소스 |

## Amadeus-L이 일반 컴패니언 및 채팅 앱을 넘어서는 이유

- **자체 12계층 로컬 기억 및 임베딩 엔진:** 단순한 기본 RAG 래퍼가 아니라 장기간 매일 이어지는 대화를 위해 전용 설계했습니다. 맞춤형 로컬 임베딩 파이프라인이 모든 채팅 탭의 하이브리드 단어+의미 회상, 다국어 검색, 파일 검색, 답변 감정 단서를 구동합니다. 백그라운드 롤링 요약, 서서히 잦아드는 단기 기분과 감정, 당신을 향한 걱정거리, 그리고 프롬프트 투입 전 언급한 과거 사진이나 PDF를 검증하는 선택형 로컬 판단 모델이 캐시 친화적 프롬프트 구조 안에서 함께 작동합니다.
- **모듈형 Live2D 아바타 & 의상 시스템:** 교체 가능한 Live2D 모델과 4가지 의상(v3.7.1 **Holly in Merlot** 크리스마스 코트(모자 폼폼 터치 반응 포함), 열린 백의, 단추 채운 백의, 브라운 재킷)을 전환할 수 있습니다. 설정에서 의상을 바꾸면 그녀가 알아채고 자연스럽게 반응합니다. 2가지 조명, 홍조 조절, 선택형 8K 텍스처, 음성 연동 34+ 애니메이션, 직접 터치 및 퀵/홀드 터치 메뉴를 지원하며, 대체 모델과 클래식 Live2D도 설정에서 언제든 선택할 수 있습니다.
- **범용 채팅 앱 수준의 데스크 기능:** YouTube 링크를 붙여넣으면 영상을 시청하고 Watch Memory에 노트를 남겨 대화 내내 참조합니다. 사진, PDF, Word, 동영상을 책상 위에 올려 함께 논의하고, 월별 갤러리로 모아 보며, 전체 채팅을 키워드나 의미로 검색하고, 그룹/보관함으로 정리하며, 검색 이유와 읽은 출처를 보여주는 실시간 웹 검색 및 날씨 조회도 가능합니다.
- **그녀만의 속마음 & 모델 추론 표시:** 매 답변 뒤 그녀의 머릿속을 스치는 짧은 속마음이 생깁니다. 보여줄지 숨길지는 그녀가 직접 결정합니다(비밀 속마음을 물어봐도 거절할 수 있습니다). ChatGPT 로그인의 추론 강도를 포함해 AI 모델의 추론 요약도 켜고 끌 수 있습니다.
- **5개국어 실제 음성, 17개 표시 언어:** 먼저 자연스러운 일본어로 대사를 작성한 뒤 같은 턴에서 사용자의 표시 언어로 번역합니다. GPT-SoVITS가 일본어(기본), 영어, 중국어(표준), 광둥어, 한국어 음성을 로컬에서 생성합니다.
- **오프라인 내장 AI 또는 원하는 최신 모델:** 원클릭으로 Gemma 4를 완전 오프라인 실행(`llama.cpp`, 6 GB+ GPU 또는 Apple Silicon 16 GB+, 설정에서 컨텍스트 크기 조절 가능)하거나, Ollama, LM Studio, Basalt, Strata, vLLM, Google Gemini, Vertex AI, OpenRouter, OpenAI, DeepSeek, Groq, ChatGPT Plus/Pro 로그인을 연결할 수 있습니다. 각 연결마다 전용 모델과 프롬프트 한도를 별도 기억합니다.
- **프라이버시와 완전한 제어권:** 모든 대화, 기억, 미디어가 내 PC에만 저장됩니다. Tailscale을 통한 스마트폰 원격 접속, 세션별 음성/기억/모델 로드 및 언로드 제어, 안정적인 원클릭 업데이터를 기본 제공합니다.

## 대화와 음성이 작동하는 방식

아마데우스는 "입으로 말하는 대사"와 "화면으로 읽는 텍스트"를 분리합니다. 한국어나 영어로 대화해도 먼저 자연스러운 일본어 대사를 만들어 음성과 기억의 일관성을 유지하고, 동시에 사용자의 표시 언어로 번역합니다.

```text
사용자 메시지 --> LLM --> 자연스러운 일본어 --> GPT-SoVITS --> 음성 (JA / EN / ZH / YUE / KO)
                     \-> 표시 언어        --> WebUI (17개 언어)
```

## 앞으로의 계획

모든 릴리스는 6 GB 로컬 GPU와 클라우드 모델 양쪽에서 테스트합니다. 전체 기능 내역은 [docs/latest-features.md](../latest-features.md)와 [docs/changelog.md](../changelog.md)에서 확인하세요.

- **대화 사이의 내면 생활:** 탭을 닫아 두어도 그녀의 일상이 이어지도록 비밀 일기와 주기적 하트비트 안부 기능을 준비 중입니다.
- **살아 숨 쉬는 아바타:** 더욱 풍부한 Live2D 모션과 자연스러운 애니메이션 연출.
- **공유 데스크 & 화면 인식:** 다중 채팅 인식 강화와 항상 위에 띄워두는 데스크톱 컴패니언 모드.
- **모바일 & AR 글래스:** 스마트폰 컴패니언 앱과 Rokid AR 글래스 지원(프로토타입 진행 중).
- **강화된 웹 & 에이전트 도구:** 캐릭터성을 해치지 않으면서 더 똑똑한 웹 읽기와 실용 워크플로 제공.

## 문서 & 라이선스

| 가이드 | 다루는 내용 |
|---|---|
| [docs/latest-features.md](../latest-features.md) | v3.7.1까지의 전체 기능 정리 |
| [docs/using-amadeus.md](../using-amadeus.md) | 일상 조작, 의상, 터치 메뉴, 데스크 미디어 팁 |
| [docs/manual-installation.md](../manual-installation.md) | 단계별 수동 설치 및 문제 해결 |
| [docs/remote-access.md](../remote-access.md) | Tailscale을 이용한 스마트폰 프라이빗 접속 |
| [docs/long-term-memory.md](../long-term-memory.md) | 로컬 장기 기억 및 회상 엔진 구조 |
| [docs/architecture.md](../architecture.md) | 코드 구조, 서비스, 포트 안내 |
| [docs/common-issues.md](../common-issues.md) | GPU, 음성, 로컬 서버 문제 해결 |
| [docs/changelog.md](../changelog.md) | 버전별 릴리스 노트 |
| [슈타인즈 게이트 0 아마데우스 해설](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | 슈타인즈 게이트 0의 아마데우스 개념, 마키세 크리스와의 차이, Amadeus-L 구현 방식 |
| [Amadeus 및 AI 컴패니언 비교](https://cmh95209.github.io/Amadeus-L/compare/) | 다른 슈타인즈 게이트 GitHub 프로젝트, Open-LLM-VTuber, SillyTavern, Jan과의 비교 |
| [장기 로컬 기억](https://cmh95209.github.io/Amadeus-L/memory/) | 몇 달간의 대화, 공유 문서, 유튜브 영상과 신뢰를 내 PC에 프라이빗하게 기억하는 이유 |
| [하드웨어 & 설치 가이드](https://cmh95209.github.io/Amadeus-L/guide/) | GPU/RAM 사양, 오프라인/클라우드 설정 안내 |

**라이선스:** Amadeus-L은 Live2D Cubism SDK 제7조 예외 조항이 포함된 [GNU AGPL-3.0-or-later](../../LICENSE) 자유 오픈소스 소프트웨어입니다([NOTICE](../../NOTICE) 및 [docs/license.md](../license.md) 참고). reflectors02의 오리지널 Amadeus 프로젝트에서 독립적으로 이어받아 개발하고 있습니다. *Steins;Gate* 및 *Steins;Gate 0* 캐릭터 지식재산권은 MAGES Inc. 및 해당 권리자에게 있으며 개인적·비상업적 팬 용도로만 사용됩니다.
