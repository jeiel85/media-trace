# MediaTrace 설계 묶음 v4.0 — Private v1 Hardened Final

이 묶음은 Windows 11 전용 WPF/.NET 10 호스트와 감독된 Python 3.13 워커로 구성한 개인용 비공개 영상 분석·다운로드 앱의 구현 직전 설계입니다. 사용자가 정상 재생 권한을 가진 비DRM 미디어만 다루며 DRM·인증·CAPTCHA·안티봇 우회는 범위 밖입니다.

## 이번 최종본에서 닫은 오류

- Windows TFM 참조 그래프 수정
- Streamlink 계약 누락 및 엔진 명칭 통일
- `FreshSourcePolicy` 필수화
- Host 계획과 Worker 실행 요청 분리
- IPC 버전 협상·방향·중복 ID·부분 읽기·동시 쓰기 보강
- HLS `METHOD=NONE` 의미 교정
- recursive redaction 및 진단 canary
- Playwright sandbox/download/profile/environment 기본값 고정
- 중앙 SSRF 정책과 FFmpeg 프로토콜 최소 허용
- yt-dlp 외부 플러그인 차단
- 외부 Python 플러그인과 Deno를 Private v1에서 제거
- `uv.lock`, uv 0.10.0, 도구 hash/SBOM 내부 관리
- PowerShell 7.4+ 요구와 캐시 없는 결정적 ZIP 검증

## 핵심 최종 문서

- `38-private-v1-security-baseline.md`: Private 전용 보안 기준
- `39-final-correction-matrix.md`: 이전 감사 항목별 반영 결과
- `40-final-validation-report.md`: 자동·수동 검증 결과와 남은 Windows 게이트

## 구현 시작

1. `23-implementation-start-guide.md`를 읽습니다.
2. Windows 11 x64에서 PowerShell 7.4+, .NET SDK 10.0.301, uv 0.10.0을 검증합니다.
3. `scripts/bootstrap-repository.ps1`로 빈 저장소를 생성합니다.
4. GOAL 0부터 순서대로 구현하고 GOAL 14 보안 게이트를 통과하기 전에는 실제 로그인 사이트를 테스트하지 않습니다.

## 주의

이 번들은 Linux 환경에서 Python 테스트·정적 검증을 수행했지만, WPF 빌드·Windows Job Object·PyInstaller Windows onedir·Chromium/FFmpeg 패키징은 깨끗한 Windows VM에서 최종 검증해야 합니다. 해당 검증이 끝나기 전 상태는 구현 준비 완료이지 배포 승인 완료가 아닙니다.
