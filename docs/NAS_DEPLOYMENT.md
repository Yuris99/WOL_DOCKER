# NAS 중계 서버 적용 기록

## Google 로그인 배포와 복구

**되돌리는 기준은 12월 14일 배포한 `4dae536`으로 고정합니다.** 11월 이미지에는 켜기 예약 기능이 없습니다. `compose.nas.yml` 단독 실행, 예전 HTTPS 배포 도구와 예전 배포 스크립트의 `-Rollback`은 사용하지 않습니다. 아래 순서는 승인 후 운영 담당자가 실행합니다.

| 항목 | 유지할 값 |
| --- | --- |
| 소스 | `4dae536034abf95ddb8c2017e77bb23418aa7bc5` |
| 12월 14일 NAS 이미지 이름(태그) | `pc-startup-web:weekday-4dae536-f6ac6e01` |
| Docker 이미지 ID | `sha256:64d16d0b1553b3c7a4b6786e4081492bb4b7f693076d6f8568fb4dc1e2be014e` |
| 운영 데이터 | NAS의 `/volume1/docker/pc-startup/data`를 `/data`로 계속 연결 |
| 실행 명령 | `python manage.py migrate --noinput && exec python manage.py serve_wol --listen=192.168.219.122:5050 --trusted-proxy=192.168.219.122 --trusted-proxy-headers=x-forwarded-proto` |

### 준비와 배포

1. **한국 시간 월~금 06:55~07:05를 피합니다.** 대기·실행 중인 작업이 없는지 확인합니다. 현재 이미지 ID, 실행 명령, HTTPS와 프록시 설정, 대상 PC의 평일 07:00 예약과 최근 에이전트 응답을 기록합니다. 예약이 다르면 임의로 바꾸지 않습니다.
2. SQLite 온라인 백업과 무결성 검사를 마치고 서버 키, 기본 Compose와 실제 적용 중인 모든 추가 파일을 안전한 곳에 보관합니다. 기존 복구용 이미지도 보존합니다. **이번 변경으로 DB 구조가 달라지지 않습니다. 복구 시에도 운영 DB와 서버 키를 그대로 씁니다.**
3. NAS 호스트의 검토된 소스 폴더에서 아래 명령을 실행합니다. 실행 중인 컨테이너 밖에 이 소스와 점검 도구를 보관합니다. `scripts/https_update`가 기존 로컬 전용 `.local/https-update`를 대체합니다. 기본 Compose 경로는 NAS의 `/volume1/docker/pc-startup/compose.nas.yml`입니다.
4. **적용 직전 NAS에서 복구용 이미지 이름과 전체 ID를 먼저 대조합니다.** 첫 줄은 표의 이름으로 보관된 이미지를 찾고, 둘째 줄은 현재 실행 중인 웹 컨테이너의 이미지 이름과 ID를 보여 줍니다.

   ```sh
   docker image inspect --format '{{.RepoTags}} {{.Id}}' pc-startup-web:weekday-4dae536-f6ac6e01
   docker inspect --format '{{.Config.Image}} {{.Image}}' pc-startup-web-1
   ```

   첫 결과의 태그 목록에 표의 이름이 있고 두 결과의 전체 ID가 모두 표와 같아야 합니다. 실행 중인 이름이 다르거나 이미지가 없거나 ID가 하나라도 다르면 배포를 멈추고 변경 이력을 확인합니다. 과거 이미지를 재빌드하거나 태그를 임의로 바꾸지 않습니다. 일치하면 `python3 -m scripts.https_update.remote 4dae536 --verify`로 실행 명령과 데이터 연결, 로그인 화면까지 확인합니다.
5. 승인된 새 로컬 이미지의 태그를 `WOL_GOOGLE_IMAGE`, 전체 Docker 이미지 ID를 `WOL_GOOGLE_IMAGE_ID`로 지정합니다. README의 Google 설정·소유자 번호와 `WOL_PASSWORD_LOGIN=1`은 보호된 배포 환경에서 전달합니다. 키를 명령 인수나 Compose 본문에 쓰지 않습니다. 기존 기본 Compose에는 Google 설정을 추가하지 않습니다.
6. `python3 -m scripts.https_update.remote google`을 실행합니다. 이 도구는 사전 검사 후 실행할 명령만 보여 줍니다. 기본 파일 → `compose.wake.4dae536.yml` → `compose.google.yml` 순서와 승인받은 대상이 맞을 때만 같은 환경에서 출력된 명령을 실행합니다. 웹 서비스 한 개만 바꾸며 새 이미지를 빌드하거나 내려받지 않습니다.
7. 웹이 준비되면 아래 두 명령으로 내부와 외부를 확인합니다. 기존 비밀번호와 Google을 모두 확인하고, 비활성화된 GUEST, 기존 장치·프리셋·이력, 월~금 07:00 활성 표시, 에이전트 응답, 관리자 권한과 로그아웃을 확인합니다. **아래 NAS 내부 복구 로그인까지 성공한 뒤에만** `WOL_PASSWORD_LOGIN=0`으로 6~7단계를 반복합니다.

```sh
python3 -m scripts.https_update.remote google --verify
python3 -m scripts.https_update.verify_public google
```

Google 화면은 HTTPS 쿠키 `__Host-wol-csrf`와 Google 버튼을 확인합니다. 비밀번호 입력칸은 없어도 됩니다. 복구한 버전에서만 `csrftoken`과 비밀번호 폼을 기대합니다. 두 명령은 로그인 페이지와 익명 상태 요청만 확인합니다. 점검 실패 시 자동 복구를 수행하지 않습니다.

### 장애 때 4dae536으로 되돌리기

1. 복구 후에는 공개 비밀번호 로그인이 다시 열립니다. 기존 비밀번호를 사용할 수 있는 계정과 외부 접근 범위를 먼저 확인합니다. GUEST는 계속 차단됩니다. 전환 때와 같은 시간대·백업·진행 중인 작업 확인이 필요합니다.
2. 보관한 소스에서 `python3 -m scripts.https_update.remote 4dae536`을 실행합니다. **기본 Compose와 고정된 예약용 추가 파일 두 개**가 함께 있고 Google 추가 파일은 빠진 명령이 나와야 합니다. 이미지 ID와 명령이 확인된 경우에만 승인 범위 안에서 그 명령을 실행합니다. DB 복사, 마이그레이션 되감기, 예약 재저장은 하지 않습니다.
3. 웹이 준비되면 `python3 -m scripts.https_update.remote 4dae536 --verify`와 `python3 -m scripts.https_update.verify_public 4dae536`을 실행합니다. 이미지 ID, 스케줄러 포함 명령, 운영 데이터 연결, 로그인 폼과 쿠키, 익명 API 거부를 확인합니다.
4. 기존 소유자 비밀번호로 로그인하고 기록한 장치와 **월~금 07:00 활성 표시**, 예약 이력, 최근 에이전트 응답을 비교합니다. PC가 꺼져 있다면 다음 정상 연결 때 응답을 확인합니다. 다음 평일 07:00의 예약 기록과 실제 부팅 여부를 구분해 확인합니다. 확인을 위해 별도 켜기·끄기 요청을 보내지 않습니다.

### NAS 내부 복구 로그인 시험

Google 장애 때도 기존 소유자가 로그인 가능한지 확인하는 절차입니다. **여기서는 이미지를 바꾸지 않습니다.** 아래 두 명령은 운영 시험 승인 후 같은 NAS의 터미널 두 개에서만 사용합니다. 로그인에 성공하면 Django의 마지막 로그인 시각이 갱신됩니다. 소유자의 기존 Django 비밀번호가 필요합니다.

1. Google 버전이 실행 중일 때 첫 번째 터미널에서 아래 명령을 실행합니다. 출력된 `/data/recovery-…/web.sock`의 실제 경로를 복사하고 터미널은 그대로 둡니다. 15분이 지나면 새 요청을 거부합니다.

```sh
docker exec -it --user 10001 pc-startup-web-1 python -B manage.py wol_recovery
```

2. 두 번째 터미널에서 아래 블록 전체를 한 번에 실행합니다. 첫 터미널의 소켓 경로와 Django 아이디를 넣고, 비밀번호는 숨김 입력이 표시될 때만 입력합니다. 소켓은 같은 컨테이너의 같은 사용자만 사용합니다. 외부 포트와 프록시는 필요 없습니다.

```sh
docker exec -it --user 10001 pc-startup-web-1 python -I -B -c '
import getpass, http.client, http.cookies, os, pathlib, socket, stat, urllib.parse
path = pathlib.Path(input("Socket path: ").strip())
if (not path.is_absolute() or path.resolve() != path or path.parent.parent != pathlib.Path("/data")
        or not path.parent.name.startswith("recovery-") or path.name != "web.sock"
        or not path.is_socket() or path.stat().st_uid != os.geteuid()
        or stat.S_IMODE(path.stat().st_mode) != 0o600):
    raise SystemExit("Check socket path, owner and permissions")

class Local(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(str(path))

jar = http.cookies.SimpleCookie()
def check(route, expected, form=None):
    client = Local("localhost")
    headers = {"Cookie": "; ".join(c.key + "=" + c.value for c in jar.values() if c.value)}
    body = None
    if form is not None:
        form["csrfmiddlewaretoken"] = jar["wol_recovery_csrf"].value
        body = urllib.parse.urlencode(form)
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        headers["Origin"] = "http://localhost"
    client.request("GET" if form is None else "POST", route, body=body, headers=headers)
    response = client.getresponse()
    for value in response.headers.get_all("Set-Cookie", []):
        jar.load(value)
    response.read()
    client.close()
    if response.status != expected:
        raise SystemExit(f"{route} returned {response.status}, expected {expected}")
    print(route, response.status)

check("/", 302)
check("/login/", 200)
check("/login/", 302, {"username": input("Django username: "), "password": getpass.getpass()})
try:
    check("/", 200)
finally:
    check("/logout/", 302, {})
check("/", 302)
print("NAS recovery login and logout OK")
'
```

3. 로그인 전에는 홈이 302, 로그인 뒤에는 200, 로그아웃 뒤에는 다시 302여야 합니다. 마지막 `NAS recovery login and logout OK` 문구를 확인합니다. 비밀번호·쿠키·응답 본문은 기록하지 않습니다.
4. 성공 여부와 관계없이 첫 번째 터미널에서 Ctrl+C를 눌러 종료합니다. 403, 시간 초과 또는 경로 오류가 나면 소켓 경로·실행 사용자·만료 여부와 소유자 계정 상태를 확인합니다. 권한을 넓히거나 소켓을 공개하지 않습니다. 성공하기 전까지 전환용 비밀번호 로그인은 유지합니다.

---

## 이전 적용 기록

아래는 Google 전환 이전의 기록입니다. 11월 이미지는 당시의 기준입니다. 지금 사용할 복구 대상은 위의 4dae536입니다. 기존 예약을 그대로 유지하며 아래의 과거 부팅 시험은 이번 로그인 전환 절차에서 제외합니다.

사용자는 보완 코드 커밋, 로컬 운영 적용, NAS 상시 중계 서버 구성을 승인했다. 실제 WOL 전송과 PC 재부팅은 보류한다. 원격 Git push와 공개 DNS·프록시·방화벽 변경은 포함하지 않는다.

### 로컬 적용

- 안정성 보완 커밋: `8d72c0e`.
- 적용 전 `.local/backups/deployment-20261027-173551/`에 SQLite 온라인 백업, 연결 설정·실행 기록·서버 키를 보관했다. 백업 DB 무결성 검사 통과. 비밀값은 출력하지 않았다.
- 실행·대기 작업과 미전송 결과가 없는 것을 확인하고 이 프로젝트의 PC 에이전트만 중지했다.
- 실제 로컬 DB에 `0004_required_default_preset` 적용 완료. 기존 PC·기본 선택·로그인 계정을 보존했다.
- 수정본 Waitress를 `127.0.0.1:5050`에, PC 에이전트를 백그라운드에 실행했다. 로그인 페이지 200, PC 최근 응답과 로그인 처리 기록 저장을 확인했고 재시작으로 새 실행이 생성되지 않았다.
- Orca와 다른 서비스는 중지·재시작하지 않았다.

### NAS 배치 준비

- 기존 NAS 후보 `192.168.219.122`의 SSH·SMB·DSM 관리 포트 응답을 확인했다. 기존 비대화식 SSH 인증은 사용 가능한 관리 권한을 제공하지 않았다. 다른 프로젝트의 제한된 서비스 계정 권한을 확대하거나 빌리지 않는다.
- 새 전용 디렉터리 `/volume1/docker/pc-startup`, Compose 프로젝트 `pc-startup`을 사용한다. 해당 경로·프로젝트가 이미 있거나 5050 포트가 사용 중이면 교체하지 않고 중단하도록 준비했다.
- 소스는 현재 Git 커밋에서 비밀값·DB·로그·pyc를 제외해 `.local/nas-deploy/source.tar.gz`로 준비한다. `manifest.json`에 커밋과 해시를 기록한다.
- 전용 NAS Compose는 호스트 네트워크로 WOL을 전달하고 `192.168.219.122:5050`에서만 수신한다. `unless-stopped`와 로그 크기 제한을 적용한다. 공개 프록시는 변경하지 않는다.
- 서버 계정과 PC 등록을 유지하도록 이미지 빌드가 끝난 뒤 로컬 서비스를 잠시 멈추고 새로운 DB 스냅샷과 서버 키를 SSH/SFTP로 전송한다. 새 NAS 데이터 폴더·파일만 컨테이너 사용자 10001 소유로 만든다. 기존 NAS 경로나 계정 권한을 바꾸지 않는다.
- NAS 관리자 비밀번호는 사용자가 별도 로컬 연결 창에 직접 입력한다. 채팅·명령행 인자·디스크에 저장하지 않는다. 기존 SSH 호스트 키 검증을 유지하며, 계정·암호·호스트 키 오류를 우회하지 않는다.
- NAS 로그인 응답, 컨테이너 상태와 PC 에이전트의 NAS 최근 응답을 확인한 뒤 배포 완료로 판정한다. 준비한 압축 파일과 이미지 빌드만으로 완료 처리하지 않는다.

준비·연결 도구와 상태 파일은 Git 제외 경로 `.local/nas-deploy/`에 있다.

### NAS 실제 적용 완료

- 사용자가 직접 관리자 인증을 입력했다. 첫 시도는 인증 거절, 다음 시도는 SFTP 채널 종료로 중단됐다. SSH 명령 채널을 확인한 뒤 파일을 SSH 표준 입력으로 전송하도록 바꾸어 성공했다. NAS의 SSH/SFTP 설정이나 사용자 권한은 바꾸지 않았다.
- NAS 배포 소스: `0ded5acc4f8a9be0179be2f2104200c8381e02aa`. 이미지 `pc-startup:0ded5acc4f8a`, 컨테이너 `pc-startup-web-1`, Compose 프로젝트 `pc-startup`이 실제 실행 중임을 확인했다.
- 전환 직전 다시 `.local/backups/nas-cutover-20261027-192924/`에 DB·서버 키·에이전트 설정/실행 기록을 백업했다. SQLite 무결성 검사 통과. 스냅샷에는 웹 계정 1개·PC 1개·프리셋 1개·실행 기록 1개가 있었다. DB와 키를 보호된 SSH 전송으로 복사했고 NAS에서 체크섬·DB 무결성을 확인한 뒤 컨테이너를 시작했다.
- 실제 주 서버: **http://192.168.219.122:5050/**. 같은 LAN/Wi-Fi에서 접속한다. 기존 웹 계정으로 로그인한다. NAS 관리자 계정과 웹 계정은 별개다.
- NAS 로그인 페이지 HTTP 200, `/api/state/` 미인증 401 확인. JavaScript·CSS·아이콘 스크립트가 배포 커밋의 파일과 동일하고 MIME 형식도 올바른 것을 확인했다.
- PC `client/agent.json`은 기존 연결 키·작업 목록을 보존하고 `server_url`만 NAS 주소로 변경했다. 에이전트 재시작 후 NAS 키 인증 성공, 상태 파일 갱신, 기본 작업 유지, 이전 작업 재실행 없음, 미전송 결과 없음 확인.
- 이중 운영을 피하려고 이전 PC 루프백 5050 서버를 종료했다. 기존 로컬 DB와 전환 전 백업은 복구용으로 보존했다. Windows 로그인 자동 시작 항목은 같은 `agent.json`을 읽으므로 다음 로그인에도 NAS를 사용한다.
- 기존 Orca 6768은 전환 후에도 HTTP 200으로 응답했다. 다른 NAS 프로젝트·공개 DNS/역방향 프록시·방화벽은 변경하지 않았다. 실제 WOL 패킷과 PC/NAS 재부팅은 하지 않았다.
- 컨테이너 자동 재시작은 `unless-stopped`로 구성했다. 실제 NAS 재부팅 후 생존과 실제 휴대폰 기기 검증은 별도 미확인이다. 인터넷/셀룰러에서의 접속 경로는 이번 LAN 배포에 포함하지 않았다.
- 상세 증거: `.local/nas-deploy/status.json`, `cutover.json`, `nas-live-verification.json`. NAS 임시 전송 자료는 해당 시도의 0700 디렉터리 안에 0600 파일로 보존했다. 관리자 비밀번호는 디스크·명령행·채팅에 기록하지 않았고 연결 종료 시 메모리 변수와 SSH 연결을 해제했다.

### 11월 운영 설정과 켜기 예약

로컬 기록 `.local/https-update/remote.py`와 `.local/demo-rollout/remote.py`의 11월 배포본(`pc-startup:demo-5937b111b16f`)을 기준으로 한다. 현재 NAS 상태는 배포 시 다시 검사한다.

- 기존 `WOL_HTTPS=1`, 허용 호스트, `WOL_TRUSTED_ORIGINS=https://wol.yuris.io`를 유지한다. Waitress는 아래 NAS 주소에서 온 `x-forwarded-proto`만 신뢰한다.
- 시연 계정은 삭제하지 않는다. 0006에서 GUEST의 활성 표시만 끈다. 대소문자 구분 없이 인증과 기존 세션 복원, PC 조회·실행·예약 API를 차단한다. 인증 백엔드가 바뀌므로 운영자도 한 번 다시 로그인해야 한다.
- 11월처럼 에이전트 응답 중에는 선택한 작업만 전달한다. 작업만 요청한 사이 응답이 끊기면 패킷을 보내지 않는다. 예약은 별도로 해당 시각에만 WOL을 보낸다.
- 0005와 0006은 예약을 활성화하지 않는다. 이전 웹 이미지로 복구해도 DB를 덮어쓰거나 GUEST를 다시 활성화하지 않는다.

### 켜기 예약 배포 후 확인

1. 배포 승인 후 NAS의 기존 SQLite DB와 서버 키를 보존해 백업합니다. 기존 Compose의 데이터 마운트, 환경값, 호스트 네트워크, 수신 주소를 유지합니다. 새 이미지를 적용할 때 NAS Compose가 실행 명령을 재정의한다면 기존 바인딩을 유지하며 다음 명령으로 바꿉니다.

   ```yaml
   command: ["sh", "-c", "python manage.py migrate --noinput && exec python manage.py serve_wol --listen=192.168.219.122:5050 --trusted-proxy=192.168.219.122 --trusted-proxy-headers=x-forwarded-proto"]
   ```

2. 배포 로그에서 `0005_scheduled_wake`와 `0006_disable_guest` 적용과 기존 주소의 웹 응답을 확인합니다. 기존 웹 계정으로 로그인한 뒤 대상 PC와 기본 프리셋이 보이는지 확인합니다. 그 PC의 기본 프리셋에 **Orca 서버 실행**이 들어 있는지 확인합니다. 빠져 있으면 기본 프리셋 변경은 별도로 승인받습니다.
3. 실제 부팅 테스트 승인을 받은 뒤, 대상 PC의 다음 시험 시각을 최소 몇 분 뒤 한국 시간으로 저장합니다. Windows에서 `shutdown /s /t 0`으로 종료하고 전원이 꺼진 것을 확인합니다. 다른 기기에서 예약 시각이 지난 뒤 **⋯ → 켜기 예약**의 시각과 **WOL 패킷 송신**을 확인합니다.
4. PC에서 Windows의 **작업 관리자 → 성능 → CPU → 작동 시간** 또는 PowerShell의 `(Get-CimInstance Win32_OperatingSystem).LastBootUpTime`으로 새 부팅 시각이 예약과 맞는지 확인합니다. 예약 결과는 NAS의 UDP 송신 결과이고, 새 부팅 시각은 대상 PC에서 확인합니다.
5. 해당 Windows 사용자로 로그인한 뒤 WOL 웹의 **최근 실행**에서 새 **전원 버튼 · 기본** 기록과 **Orca 서버 실행** 결과를 확인합니다. Windows 시작프로그램의 `PC-startup-agent.cmd`가 기존 에이전트를 실행합니다. Orca는 PC에서 `orca status --json`으로 런타임 응답을 확인하고, 작업을 사용할 기기의 기존 Orca 접속 경로에서 다시 연결해 확인합니다.
6. 실제로 사용할 예약을 월~금 한국 시간 07:00으로 저장하고 다시 열어 확인합니다. 키위가 이미 Orca에 예약한 일회성 작업이 있다면 테스트 시각 이후 Orca에서 해당 작업의 실행 결과를 별도로 확인합니다.
