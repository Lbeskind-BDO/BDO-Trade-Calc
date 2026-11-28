# BDO 가공무역 수익 계산기

검은사막 가공무역 상자의 순수익을 계산하고 순위를 보여주는 도구입니다. (초대받은 사람 전용)

- **PC 앱(Windows)**: [Releases](../../releases)의 `BDOTradeCalcSetup.exe` 를 받아 설치한 뒤, 받은 **초대 코드**를 입력해 이 컴퓨터를 등록합니다. 같은 컴퓨터에서 다시 설치해도 초대 코드의 기기 수는 늘지 않습니다.
- **웹앱(폰/PC)**: 받은 초대 링크를 열면 됩니다. 홈 화면에 설치할 수도 있습니다.
- 앱은 새 버전이 나오면 자동으로 알려 주고, 승인하면 검증 후 설치합니다.

## 개발
```
cd frontend && npm ci && npm run build          # 프론트엔드
python -m pip install -r backend/requirements.txt pytest httpx && python -m pytest
python desktop_app.py                           # 데스크톱 앱 실행 (BDO_MOCK=1 이면 모의 시세·인증 생략)
```
릴리스: `git tag v1.2.0 && git push --tags` → GitHub Actions 가 설치 파일을 빌드해 릴리스에 올립니다.
