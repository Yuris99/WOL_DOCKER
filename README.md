# PC 시작 작업 (기존 WOL Docker)

전원 버튼으로 켜면 기본 프리셋을, 모바일에서 켜면 이번에 선택한 작업을 실행하는 개인용 도구입니다. 이름은 임시입니다.

## 현재 구현

- 모바일 웹에서 PC와 작업을 선택하고 WOL 요청 보내기
- PC별 반복 켜기 예약과 최근 WOL 송신 결과 확인
- 체크한 조합을 프리셋으로 저장·변경하고 기본 프리셋 지정
- 새 PC 등록 시 빈 `기본` 프리셋 자동 생성, 기본 해제·사용 중인 기본 프리셋 삭제 제한
- 원격 요청이 있으면 기본 프리셋보다 먼저 한 번 실행
- 대기 요청 취소, 5분 만료, 작업별 결과와 최근 PC 응답 표시
- Windows 로그인 세션에서 프로그램·폴더·등록한 스크립트 실행
- PC 로컬 작업 설정 GUI와 명시적으로 실행하는 로그인 자동 시작 등록 명령
- Django 로그인·CSRF, PC별 연결 키, PC 로컬 허용 목록
- 서버: Django 5.2 + SQLite. PC 에이전트: Python 표준 라이브러리.

서버는 PC와 같은 LAN에 계속 켜져 있어야 합니다. NAS는 가능한 설치 위치 중 하나입니다. GUI 프로그램의 시작 시점은 **Windows 로그인 후**입니다. 자동 로그인, BIOS, 공유기 설정은 이 프로그램이 바꾸지 않습니다.

## 서버 로그인과 전환 순서

Google Cloud에서 웹 애플리케이션 클라이언트 `WOL (wol.yuris.io)`의 승인된 리디렉션 URI를 `https://wol.yuris.io/login/google/callback/`로 등록합니다. [Google 서버 로그인 안내](https://developers.google.com/identity/protocols/oauth2/web-server)에 따라 끝의 슬래시까지 맞춥니다.

배포 환경에서만 다음 값을 주입합니다. NAS용 별도 Compose를 쓰면 같은 변수를 웹 서비스에 전달해야 합니다. 실제 값은 빌드 파일이나 저장소에 넣지 않습니다.

| 변수 | 의미 |
| --- | --- |
| `WOL_OWNER_ID` | 기존 Django 소유자 계정의 숫자 PK. 계정이 활성 상태여야 하며 GUEST는 사용할 수 없습니다. |
| `WOL_GOOGLE_CLIENT_ID`, `WOL_GOOGLE_CLIENT_SECRET` | 웹 클라이언트의 ID와 보안 비밀 |
| `WOL_GOOGLE_ALLOWED_ACCOUNTS` | 확인된 이메일 주소를 키로, Google의 고유 계정 ID인 `sub` 문자열을 값으로 둔 JSON 객체. 예시 형식은 `{"owner@example.invalid":"SUBJECT_PLACEHOLDER"}`입니다. |
| `WOL_PASSWORD_LOGIN` | 기본값 0. 전환 기간에만 1로 두면 기존 소유자의 비밀번호 로그인을 함께 사용할 수 있습니다. |

- 허용 목록의 모든 계정은 같은 소유자 권한으로 모든 PC를 봅니다. 소유자 한 명으로 시작하세요. 아래 순서로 본인 계정의 고유 번호를 확인합니다. 이메일만 보고 계정을 자동 연결하거나 새 사용자를 만들지 않습니다.
- 공개 웹은 `WOL_HTTPS=1`, `WOL_DEBUG=0`으로 두고 호스트 목록에 `wol.yuris.io`를 포함합니다. 프록시가 원래 호스트를 전달하고 기존의 신뢰한 프록시에서만 HTTPS 표시를 수용하도록 유지합니다. 콜백 쿼리는 로그에서 제외합니다. Google 토큰 교환과 인증서 확인을 위한 외부 HTTPS 연결이 필요합니다.
- 전환 직후 기존 세션으로는 들어갈 수 없습니다. Google 로그인, 장치·이력 조회, 관리자 권한, 로그아웃과 NAS 내부 복구 로그인까지 확인한 뒤 비밀번호 설정을 0으로 재적용하세요. 비밀번호 세션도 다음 요청에서 거부됩니다. 미설정 상태에서는 자동으로 비밀번호 화면을 열지 않습니다.
- 배포와 복구는 `docs/NAS_DEPLOYMENT.md`의 **Google 로그인 배포와 복구** 순서를 따릅니다. 복구 이미지는 평일 예약을 실행하는 `4dae536`입니다. 구형 Compose 하나만 사용하면 예약이 멈출 수 있습니다.
- Google 시계와 서버 시계 차이는 [ID 토큰 발급·만료 시각 검사](https://google-auth.readthedocs.io/en/latest/reference/google.oauth2.id_token.html)에서 10초까지 허용합니다. 서버의 시각 동기화는 계속 유지합니다.

### 꾸꾸가 Google 계정 고유 번호(sub)를 확인하는 순서

1. 개인 창에서 [Google OAuth 2.0 Playground](https://developers.google.com/oauthplayground/)를 엽니다. 주소의 도메인이 `developers.google.com`인지 확인합니다.
2. 오른쪽 위 톱니바퀴에서 **OAuth endpoints**를 Google로, **Access type**을 Online으로 둡니다. **Use your own OAuth credentials**는 체크하지 않습니다. WOL 클라이언트 키를 입력하거나 복귀 주소를 추가할 필요가 없습니다.
3. **Step 1** 입력칸에 `openid email`을 한 줄로 넣고 **Authorize APIs**를 누릅니다. WOL에서 쓸 계정을 선택합니다. 메일 내용이나 파일 접근 권한을 요구하면 중단합니다.
4. **Step 2**에서 **Exchange authorization code for tokens**를 누릅니다. 토큰은 복사하지 않습니다.
5. **Step 3**에서 방식은 **GET**, Request URI는 `https://openidconnect.googleapis.com/v1/userinfo`로 두고 **Send the request**를 누릅니다. 이 주소는 [Google 공식 계정 정보 조회 주소](https://developers.google.com/identity/openid-connect/openid-connect#discovery)입니다.
6. 오른쪽 응답이 200이고 `email`이 선택한 주소와 같고 `email_verified`가 `true`인지 확인합니다. `sub` 옆 따옴표 안의 긴 값을 처음부터 끝까지 그대로 사용합니다. 숫자로 변환하면 뒷자리가 달라질 수 있습니다. 확인 항목이 빠지거나 다르면 등록하지 않습니다.
7. 배포용 비공개 설정에만 이메일과 `sub`를 한 쌍으로 넣습니다. 위 표의 형식을 참고합니다. 화면이나 응답 전체를 공유하지 말고 개인 창을 닫습니다. WOL 서버는 실제 로그인 때 Google이 서명한 ID 토큰에서 두 값을 다시 확인합니다.

## 서버를 로컬에서 실행하기

Python 3.12 기준, 프로젝트 폴더의 PowerShell에서:

~~~powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -B manage.py migrate
.venv\Scripts\python.exe -B manage.py createsuperuser
$env:WOL_OWNER_ID = Read-Host "생성한 소유자 계정의 숫자 PK"
$env:WOL_PASSWORD_LOGIN = "1"
.venv\Scripts\python.exe -B manage.py serve_wol --listen=127.0.0.1:5050
~~~

http://127.0.0.1:5050 에서 방금 만든 계정으로 로그인합니다.

실제 데이터와 자동 생성 비밀키는 프로젝트의 `.local/`에 저장됩니다. 예전 루트 `db.sqlite3`는 사용하지 않습니다. 계정 비밀번호와 PC 설정 파일은 Git에 넣지 마세요.

다른 LAN 장치에서 접속하려면 서버 주소를 허용하고 해당 인터페이스에서 수신해야 합니다. 아래 값은 예시이므로 실제 서버 주소로 바꿉니다.

~~~powershell
$env:WOL_ALLOWED_HOSTS = "localhost,127.0.0.1,192.168.0.10"
.venv\Scripts\python.exe -B manage.py serve_wol --listen=192.168.0.10:5050
~~~

HTTP에서 사람용 비밀번호 로그인은 같은 컴퓨터의 루프백으로 제한합니다. LAN에서 PC 에이전트는 기존 연결 키를 사용합니다. 프록시 뒤의 HTTPS를 쓸 때는 `WOL_HTTPS=1`, `WOL_TRUSTED_ORIGINS=https://실제주소`를 설정합니다.

## PC 연결 및 작업 추가

1. 웹의 **새 PC 연결**에 이름, MAC, LAN 브로드캐스트 주소, 포트를 입력합니다.
2. **PC 등록하고 설정 파일 받기**를 누릅니다. 내려받은 `agent.json`에는 해당 PC의 연결 키가 있습니다.
3. 대상 Windows PC에 Python 3.12와 이 프로젝트의 `client/` 폴더를 준비하고, 그 폴더에 `agent.json`을 보관합니다. 설정 파일의 `server_url`은 PC에서도 접속 가능한 서버 주소여야 합니다.
4. 해당 PC에서 로컬 설정 창을 열어 작업을 추가합니다.

~~~powershell
python client.py --config agent.json --configure
~~~

프로그램, 폴더, 스크립트 중 종류를 고르고 파일 선택 창으로 등록합니다. 프로그램의 추가 인자가 필요하면 `agent.json`의 해당 작업에 `"args": ["인자1", "인자2"]` 형식으로 넣습니다. 모바일에는 작업 이름과 ID만 보내며 PC의 경로나 인자는 보내지 않습니다.

5. 에이전트를 실행합니다.

~~~powershell
python -B client.py --config agent.json
~~~

PC가 서버에 작업 목록을 알려 주면 모바일에서 체크·프리셋 저장·기본값 지정을 할 수 있습니다. 실행 중 로컬 작업 설정을 바꿨다면 에이전트를 종료하고 다시 시작합니다.

6. 동작을 직접 확인한 뒤, 원할 때만 Windows 로그인 자동 시작을 등록합니다.

~~~powershell
python -B client.py --config agent.json --install-startup
~~~

이 명령은 현재 사용자의 시작프로그램 폴더에 `PC-startup-agent.cmd`를 만듭니다. 기존 파일이 있으면 덮어쓰지 않습니다. 해제하려면 해당 바로가기를 시작프로그램 폴더에서 제거합니다.

## Orca 서버를 시작 작업으로 등록하기

PC 작업 설정 창에서 작업 이름을 `Orca 서버 실행`으로 쓰고 **스크립트 추가**로 `client/execlist/start_orca_server.py`를 선택합니다.

이 파일은 설치된 Orca의 상태를 먼저 확인합니다. 같은 프로필의 런타임이 이미 응답하면 중복 실행하지 않습니다. 응답하는 런타임이 없으면 `orca serve --no-pairing`을 백그라운드에서 시작합니다. 프로필 잠금 거부는 그대로 실패로 보고하며 강제로 해제하지 않습니다.

새로 시작한 뒤에는 최대 35초 동안 `orca status --json`의 실제 연결 응답을 확인합니다. 프로세스가 살아 있다는 이유만으로 성공 처리하지 않습니다. 제한 시간 안에 응답하지 않으면 실패를 기록하고 이 스크립트가 새로 시작한 프로세스만 정리합니다. 기존 Orca 프로세스는 종료하지 않습니다.

자동 실행으로 새 페어링 권한을 발급하지 않습니다. 원격 연결 설정은 Orca에서 사용자가 직접 진행합니다. 진단 로그는 프로젝트의 `.local/orca-server.log`에 저장됩니다. 로컬 연결 및 자동 시작 등록 확인 내역은 `docs/VALIDATION.md`를 참고하세요.

## 실행 규칙과 한계

- 로그인 직후 서버에 유효한 원격 요청이 있으면 그 작업만 실행합니다. 빈 작업 목록으로 요청하면 PC만 켭니다.
- 원격 요청이 없으면 기본 프리셋을 실행합니다. 아무 작업도 실행하지 않으려면 기본 프리셋에 빈 조합을 저장합니다. 기존 데이터에 기본값이 없으면 마이그레이션에서 `기본`을 지정하며, 이미 지정된 조합은 보존합니다.
- 기본 작업은 Windows 로그인 세션당 한 번 처리합니다. 설정 반영을 위해 에이전트를 다시 시작해도 같은 로그인에서는 재실행하지 않습니다. 로그인 세션을 확인할 수 없으면 기본 자동 실행을 건너뛰고 원격 요청만 받습니다.
- 이전 버전의 실행 기록이 있는 첫 업그레이드에서는 중복 실행 방지를 위해 현재 로그인에서 기본 작업을 건너뜁니다. 다음 Windows 로그인부터 정상 처리합니다. 기존 실행 기록 파일을 지우면 이 중복 방지 정보도 사라집니다.
- 작업은 화면에 나열된 순서로 시작합니다. GUI 프로그램의 완전한 로딩까지 기다리지는 않습니다.
- 프로그램·폴더는 **시작/열기 요청 전달**, 스크립트는 **종료 코드 0**을 성공으로 표시합니다.
- 각 스크립트는 최대 60초 동안 실행합니다. 지원 확장자는 cmd, bat, ps1, py입니다.
- 에이전트는 대기 중 서버를 5초 간격으로 확인합니다. 작업 실행 중에는 별도 스레드가 10초마다 최근 응답과 현재 작업의 실행 제한 시간을 갱신합니다. 이 기능을 쓰려면 서버와 에이전트 양쪽에 해당 버전이 적용돼 있어야 합니다.
- 요청 수신 응답이 유실되면 같은 에이전트 세션에 다시 전달하지만, 로컬 실행 기록으로 중복 시작을 막습니다.
- 작업 실행 중 응답이 10분간 끊기면 **결과 확인 필요**로 표시합니다. 정상 응답이 이어지는 긴 작업은 제한 시간을 연장하며, 종료되거나 이미 만료된 작업은 응답 갱신으로 되살리지 않습니다. 자동으로 재실행하지 않습니다.
- 서버 연결을 30초 동안 시도해도 실패하면 마지막으로 저장한 기본 프리셋을 같은 로그인에서 한 번 실행합니다. 최초 연결 전에는 로컬 설정의 `default_action_ids`를 사용합니다. 서버에 대기 중인 원격 요청은 확인할 수 없으며, 연결 복구 후 아직 유효한 원격 요청이 추가로 실행될 수 있습니다. 이미 오프라인으로 처리한 기본 작업은 재실행하지 않고 결과를 전달하며, 서버 조합에만 있던 작업은 실행하지 않았다고 보고합니다.
- **최근 PC 응답 없음**은 PC 전원이 꺼졌다는 뜻이 아닙니다. 에이전트 종료, 로그아웃, 네트워크 문제도 포함합니다.
- WOL에는 PC의 BIOS/NIC 지원·설정과 LAN 도달성이 필요합니다. 물리 장비에서 별도로 검증해야 합니다.
- 웹에서 원격 종료, 임의 명령 입력, 로그인 우회는 제공하지 않습니다.
- 기존 `sync.sh`는 과거 NAS 경로와 삭제 동기화를 포함한 원본 자료입니다. 새 버전에서는 사용하지 않습니다.

## 평일 아침에 PC 켜기

1. 웹에 로그인하고 위쪽에서 대상 PC를 고릅니다.
2. **⋯ → 켜기 예약**에서 월~금을 선택하고 한국 시간 07:00을 입력합니다.
3. **예약 사용**에 체크하고 **예약 저장**을 누릅니다. PC마다 예약 하나를 저장할 수 있습니다. 예약을 멈추려면 체크를 해제하고 저장합니다.

예약은 NAS에서 상시 실행하는 서버의 `serve_wol` 명령이 평가합니다. 서버는 현재 예약 분 안에서만 송신하고 DB에 회차를 기록해 두 번 보내지 않습니다. 설정은 다음 회차부터 적용합니다. 송신 중 서버가 끊겨 결과를 기록하지 못한 회차는 **송신 결과 미확인**으로 남습니다.

예약은 WOL 패킷만 보냅니다. 로그인 뒤에는 평소처럼 유효한 수동 요청이 우선하고, 해당 요청이 없으면 기본 프리셋이 실행됩니다. 전날 키위에 부탁한 일회성 작업은 Orca에서 별도로 예약합니다. NAS 배포와 실제 부팅 확인 절차는 [NAS 배포 기록](docs/NAS_DEPLOYMENT.md)을 참고하세요.

## 예시 화면 미리보기

~~~powershell
.venv\Scripts\python.exe -B scripts\preview.py
~~~

http://127.0.0.1:5055 에서 열립니다. 미리보기 계정 정보는 `.local/preview/preview-login.json`에만 저장됩니다.

예시 데이터는 `.local/preview/`에 분리됩니다. 미리보기는 실제 WOL 전송을 차단하고 실제 PC 에이전트 접속도 거부합니다. 5055번 루프백 주소에서만 실행합니다. 사용자가 등록한 실제 PC 설정을 넣지 마세요.

## Docker / Linux NAS

현재 실사용 주 서버는 **http://192.168.219.122:5050/** 입니다. 같은 LAN/Wi-Fi에서 기존 웹 계정으로 로그인합니다. PC 에이전트도 이 NAS 주소를 사용합니다. 기존 PC 루프백 서버는 종료했고 데이터와 백업은 보존했습니다. 실제 적용 기록과 제한은 [NAS 배포 기록](docs/NAS_DEPLOYMENT.md)에 있습니다.

`docker-compose.yml`은 일반 Linux 호스트 네트워크용 구성입니다. 실제 NAS에는 전용 디렉터리와 bind 데이터 저장소를 사용하는 `compose.nas.yml`을 배치했습니다. 컨테이너 실행·로그인 보호·PC 에이전트 연결은 검증했으며 실제 WOL 부팅과 Docker Desktop에서의 LAN WOL 동작은 아직 검증하지 않았습니다.

Docker 이미지의 기본 실행 명령은 마이그레이션 뒤 웹과 예약 처리를 함께 시작합니다. 기존 NAS Compose가 실행 명령을 재정의한다면 [NAS 배포 기록](docs/NAS_DEPLOYMENT.md)의 예약 기능 적용 절차를 따르세요.

다른 NAS에 새로 설치한다면 `.env`에 실제 호스트 이름/IP와 필요시 HTTPS 설정을 적습니다. 아래는 기본 Compose 구성의 새 설치 절차입니다. 기존 실사용 데이터 위에서 새 계정을 만들거나 덮어쓰지 마세요.

~~~sh
docker compose build
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose up -d
~~~

서버 데이터는 `wol_data` 볼륨에 저장됩니다. PostgreSQL 서비스는 사용하지 않습니다.

## 검증

~~~powershell
.venv\Scripts\python.exe -B manage.py test wol_app
.venv\Scripts\python.exe -B -X utf8 -m unittest client.test_client
.venv\Scripts\python.exe -B -X utf8 -m unittest client.test_orca_launcher
.venv\Scripts\python.exe -B manage.py check
.venv\Scripts\python.exe -B manage.py makemigrations --check --dry-run
node --check wol_app/static/js/wake_on_lan.js
~~~

서버 테스트에서는 WOL 소켓을 모의 처리합니다. 에이전트 테스트에서는 실제 사용자 프로그램을 실행하지 않습니다. 확인 결과와 미검증 항목은 `docs/VALIDATION.md`를 참고하세요.

글꼴: IBM Plex Sans, SIL Open Font License. `wol_app/static/fonts/OFL.txt` 참고.
