# 작업 아이콘과 색 저장 사양 (메인 세션 요청)

디자인 세션이 웹 표시와 설정창 선택을 구현했다. 설정창은 `agent.json`에 두 필드를 저장한다. 남은 것은 에이전트 → 서버 → 웹 전달이다. 이 문서의 변경은 서버·에이전트·설정창에 걸치므로 메인 세션이 맡는다.

## 웹에서 이미 되는 것

- `wol_app/static/js/task_icons.js`가 아이콘 24개와 색 6가지를 정의한다.
- 작업 타일과 프리셋 카드의 조각 아이콘은 `action.icon`, `action.color`를 읽는다.
- 값이 없거나 목록에 없으면 종류별 기본 아이콘(program → `window`, folder → `folder`, script → `terminal`)과 보조색으로 그린다. 지금의 실제 데이터도 그대로 표시된다.
- 미리보기(`scripts/preview.py`)는 예시 데이터에 두 필드를 직접 넣어 보여 준다.

## 필드

작업 항목(`agent.json`의 `actions[]`, 서버 `Device.actions`)에 선택 필드 두 개를 추가한다.

| 필드 | 값 | 없을 때 |
| --- | --- | --- |
| `icon` | `window` `folder` `terminal` `server` `browser` `code` `remote` `chat` `mail` `music` `video` `game` `download` `cloud` `backup` `database` `document` `note` `image` `calendar` `chart` `lock` `settings` `bolt` | 종류별 기본 아이콘 |
| `color` | `slate` `blue` `teal` `green` `amber` `rose` | 보조색(무채색) |

```json
{"id": "orca", "label": "Orca 서버 실행", "kind": "script", "path": "...", "args": [], "icon": "server", "color": "teal"}
```

## 필요한 변경

1. **서버 `wol_app/services.py` `validate_catalog`**: 지금은 `id/label/kind`만 남긴다. `icon`, `color`가 있으면 위 허용 목록에 있는지 확인하고 함께 저장한다. 목록 밖의 값은 거부하지 말고 버린다. 에이전트와 웹의 배포 시점이 달라도 동기화가 실패하지 않게 하기 위해서다.
2. **에이전트 `client/client.py` `Agent.catalog`**: 지금은 `id/label/kind`만 올린다. `icon`, `color`가 있으면 함께 올린다. 실행에는 쓰지 않는다.
3. **설정창 `client/configure.py`**: 완료(디자인 세션). 조각 타일 격자와 편집 패널에서 아이콘 24개, 색 6가지를 고르고 `agent.json`에 저장한다. 아이콘 데이터는 `client/task_icons.py`에 웹과 같은 값으로 두고, `client/test_task_icons.py`가 두 파일이 같은지 확인한다.
4. **테스트**: 허용 값 저장, 목록 밖 값 무시, 필드 없는 기존 카탈로그 유지.

## 범위 밖

- 프로그램 exe에서 실제 아이콘을 추출하는 기능
- 웹에서 아이콘과 색을 편집하는 기능(작업 편집 자체가 설정창에만 있음)
