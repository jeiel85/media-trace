<div align="center">

![MediaTrace](docs/assets/social-preview.png)

# MediaTrace

**당신이 접근 권한을 가진 웹 미디어를 찾아내고, 설명하고, 저장합니다.**

웹 페이지에서 접근이 허용된 **비DRM** 미디어를 찾아 무엇을 왜 찾았는지 설명하고 저장하는
Windows 11 전용 로컬 데스크톱 앱입니다. 여러 독립 추출 엔진을 하나의 감사 가능한
파이프라인 뒤에서 실행하며, 보호 미디어를 인지합니다.

![Platform](https://img.shields.io/badge/platform-Windows%2011%20x64-0078D6?logo=windows11&logoColor=white)
![.NET](https://img.shields.io/badge/.NET-10-512BD4?logo=dotnet&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Local-only](https://img.shields.io/badge/local--only-no%20cloud%20·%20no%20telemetry-06B6D4)
![Status](https://img.shields.io/badge/status-v0.1.0%20·%20unsigned-7C3AED)

[English README](README.md) · [다운로드](https://github.com/jeiel85/media-trace/releases/latest) · [설계 문서](docs/design)

</div>

---

## 개요

MediaTrace는 **한 명의 사용자, 하나의 Windows 계정**을 위한 데스크톱 도구입니다. 전적으로
로컬에서 동작하며 클라우드 백엔드·텔레메트리·광고·계정 가입이 없습니다. MediaTrace가 소유한
브라우저 프로필에서 정상적으로 재생할 수 있는 미디어를 저장하도록 돕는 것이 목적입니다.

핵심 아이디어는 **어떤 단일 라이브러리도 모든 것을 보지는 못한다**는 것입니다. MediaTrace는
여러 독립 엔진(yt-dlp, Streamlink, 정적 파싱, Playwright 브라우저)의 근거를 융합하고, 각
후보를 어떤 엔진이 찾았는지 알려주므로 분석 결과가 블랙박스가 아니라 설명 가능합니다.

## 범위

MediaTrace의 경계는 의도적으로 좁습니다.

| ✓ 하는 것 | ✕ 하지 않는 것 |
|---|---|
| 접근 권한이 있는 미디어 분석 | DRM 우회·보호 미디어 복호화 |
| 후보의 출처·근거·계보 설명 | CAPTCHA 해결·안티봇 무력화 |
| 비DRM 직접 파일·HLS·DASH 저장 | 페이월·인증·접근 제어 우회 |
| 모든 데이터를 로컬·마스킹·감사 가능 상태로 유지 | 브라우저 자격증명 가져오기·기본 플레이리스트 크롤링 |

보호 미디어 근거 — HLS 암호화, DASH `ContentProtection`, EME 호출, `encrypted` 미디어
이벤트, 라이선스 트래픽 — 가 감지되면 해당 후보는 **protected**로 표시되고 다운로드 자격이
비활성화됩니다. 반드시 접근 권한이 있는 미디어에만 사용하세요.

## 기능

- **다중 엔진 분석** — yt-dlp와 Streamlink를 애플리케이션 소유 옵션으로 각 Python API를 통해
  실행하고(머신 전역 설정 미로드), 제한된 정적 HTML/JSON 파싱을 더합니다.
- **브라우저 보조 탐지** — MediaTrace 소유 영속 Chromium 프로필로 headed Playwright 세션을
  선택 실행해, 재생하는 동안 page·popup·frame·request·response·download·미디어 요소 근거를 관찰합니다.
- **매니페스트 분석** — HLS·DASH 매니페스트를 variant·오디오 그룹·자막·코덱·대역폭·해상도·
  live/VOD 상태로 전개합니다.
- **결정론적 후보 융합** — 여러 엔진의 동등한 후보를 계보를 보존한 채 병합하고, 가중 근거로
  순위를 노출합니다.
- **보호 미디어 인지** — DRM은 절대 우회하지 않으며, 보호 후보는 다운로드 계획 이전에 차단됩니다.
- **로컬·비공개·마스킹** — 영속 상태는 로컬 SQLite에 저장하고, 정확한 요청 URL은 secret 범위
  메모리에만 두어 UI·로그·내보낸 계약에서 마스킹합니다.
- **포터블** — 워커·FFmpeg·Chromium·uv를 포함한 자체 완결 패키지. 압축만 풀어 실행하며 추가
  설치가 없습니다.

## 동작 방식

```text
URL → 검증 → yt-dlp 프로브 → Streamlink → 정적 분석
    → 브라우저 분석 → 후보 융합 → 매니페스트 분석 → 다운로드 계획
```

1. **검증·프리플라이트** — 작업당 HTTP/HTTPS 페이지 URL 하나. `file:`·`javascript:`·`data:`·
   `blob:` 루트는 거부하고, 원본 URL을 불변 소스로 보존합니다.
2. **오픈소스 엔진 프로브** — yt-dlp(`download=false`) 후 Streamlink를 독립 추출 경로로 실행하며,
   실패 시 작업을 중단하지 않고 다음 단계로 넘어갑니다.
3. **정적 + 브라우저 분석** — 제한된 정적 파싱이 `<video>`/`<source>`·Open Graph·JSON-LD·
   initial-state 블록을 조사하고, 선택적 headed 브라우저가 정적 분석이 닿지 못하는 실재생을 관찰합니다.
4. **융합·순위·매니페스트 분석** — 후보를 계보와 함께 결정론적으로 병합한 뒤 HLS/DASH
   매니페스트를 variant와 트랙으로 파싱합니다.
5. **계획·다운로드** — 다운로드는 불변 `DownloadPlan` 스냅샷에서만 시작되고, FFmpeg가 출력을
   마무리하며, 컨테이너 대 코덱 호환성을 미리 보여줍니다.

모든 단계는 typed start·progress·evidence·completion·failure·cancellation 이벤트를 발생시키며,
워커 작업·자식 도구·브라우저 프로필을 잠긴 채 남기지 않고 취소할 수 있습니다.

## 아키텍처

MediaTrace는 **하이브리드 프로세스 아키텍처**를 사용합니다. 신뢰된 .NET 호스트와 감독되는
교체 가능한 Python 워커가 버전 관리되는 프레임 stdio IPC 계약으로 통신합니다. 워커가 죽어도
호스트 프로세스나 SQLite 데이터베이스를 손상시킬 수 없습니다.

```text
┌─ MediaTrace.App — WPF / Generic Host ───────────────────────┐
│  UI · navigation · localization · composition               │
├─ Application / Domain / Contracts ──────────────────────────┤
│  use cases · policy · state machines · immutable plans      │
├─ Persistence ── Security ──────── Downloads ────────────────┤
│  SQLite only    DPAPI/redaction   queue + finalization      │
├─ PythonBridge ───────────── Tooling ───────────────────────┤
│  supervisor + framed IPC    hashes + process lifecycle      │
└──────────────────────────── framed stdio protocol ─────────┘
                                     │
┌─ MediaTrace Python Worker ─────────▼────────────────────────┐
│  orchestration · extraction · browser · manifests           │
│  yt-dlp · Streamlink · Playwright · HTTPX/static parsers    │
│  FFmpeg / FFprobe (supervised descendants)                  │
└─────────────────────────────────────────────────────────────┘
```

**기술 스택:** WPF/.NET 10 · Python 3.13 · yt-dlp · Streamlink · Playwright(Chromium) ·
FFmpeg/FFprobe · SQLite · 프레임 stdio IPC · DPAPI + 마스킹.

## 다운로드·실행

1. 최신 **[포터블 ZIP 릴리즈](https://github.com/jeiel85/media-trace/releases/latest)**
   (`MediaTrace-<version>-win-x64.zip`)를 내려받습니다.
2. 원하는 위치에 압축을 풉니다.
3. **`MediaTrace.App.exe`** 를 실행합니다.

워커·FFmpeg·Chromium·uv가 번들되어 있어 Python·설치 프로그램·추가 도구가 필요 없습니다.

> [!NOTE]
> **요구 사항:** Windows 11 x64.
> 이 빌드는 **서명되지 않았으므로**(코드 서명 인증서 없음) 첫 실행 시 Windows SmartScreen이
> 경고할 수 있습니다. 현재 유의 사항은 [릴리즈 상태](#릴리즈-상태)를 참고하세요.

## 소스에서 빌드

포터블 패키지 빌드에는 Windows 11 x64, PowerShell 7.4+, .NET SDK 10.0.301, Python 3.13,
uv 0.10.0과 외부에서 제공되는 FFmpeg·Chromium·uv 바이너리가 필요합니다.

- PyInstaller 워커 빌드: [`scripts/build-python-worker.ps1`](scripts/build-python-worker.ps1)
- 릴리즈 레이아웃 조립: [`scripts/build-portable-package.ps1`](scripts/build-portable-package.ps1)

빌드 → 패키징 → 배포의 전 과정은 `vX.Y.Z` 태그 푸시로 트리거되는
[`.github/workflows/release.yml`](.github/workflows/release.yml)에 자동화되어 있습니다. 정확한
툴체인과 레이아웃은 [`docs/design/13-packaging-and-toolchain.md`](docs/design/13-packaging-and-toolchain.md)를 참고하세요.

## 릴리즈 상태

초기 미서명 빌드입니다. 현재 릴리즈의 알려진 유의 사항:

- **미서명** — 코드 서명 인증서가 없어 첫 실행 시 SmartScreen 경고 가능.
- **FFmpeg 라이선스** — 번들된 FFmpeg는 GPL 풀 빌드(gyan.dev)입니다. ADR-0009에 따라 공개
  재배포 전에는 LGPL/shared 빌드가 필요합니다.
- **`THIRD_PARTY_NOTICES.txt`** — 병합 SBOM 고지 작업(MT-133) 대기 중인 placeholder 상태.
- **플랫폼** — Windows 11 x64 전용. macOS/Linux/모바일은 1.0 비목표.

## 문서

전체 설계 묶음은 [`docs/design/`](docs/design)에 있습니다 — 요구사항, 아키텍처, 도메인 모델,
분석/다운로드 파이프라인, 보안·프라이버시 기준, 위협 모델, 테스트 전략, 패키징, 추적성
매트릭스. [`23-implementation-start-guide.md`](docs/design/23-implementation-start-guide.md)부터
시작하세요.

정적 랜딩 페이지가 [`docs/`](docs/index.html)에 준비되어 있습니다(아직 미게시).

## 라이선스·고지

MediaTrace는 성숙한 오픈소스 구성요소(yt-dlp, Streamlink, Playwright, FFmpeg 등)를 각 라이선스에
따라 재사용합니다. OSS 재사용·SBOM 관련 내용은
[`docs/design/28-open-source-reuse-catalog.md`](docs/design/28-open-source-reuse-catalog.md)와
[`docs/design/32-oss-compliance-and-sbom.md`](docs/design/32-oss-compliance-and-sbom.md)를 참고하세요.
MediaTrace 애플리케이션 자체는 **독점 소프트웨어**로, 현재 오픈소스 라이선스로 배포되지
않습니다 — [`LICENSE`](LICENSE) 참고. 소스 공개나 공개 재배포 결정에는 별도의 라이선스·보안·
배포 검토가 필요합니다.
