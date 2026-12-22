# WaterWidget Mac 설치 및 빌드 안내

## 방법 1. Mac용 설치 파일(.dmg) 만들기 (한 번만 실행)

1. 맥에서 **터미널(Terminal)** 앱을 엽니다.
2. 이 폴더로 이동한 뒤 아래 명령어를 순서대로 입력합니다:
   ```bash
   chmod +x build_mac.sh
   ./build_mac.sh
   ```
3. 완료되면 `dist/WaterWidget_Mac.dmg` 파일이 생성됩니다.
4. `WaterWidget_Mac.dmg`를 더블클릭해 연 뒤, **`WaterWidget.app`을 `Applications` 폴더로 드래그**하면 설치가 끝납니다.

> **참고 (Python 3가 없는 Mac인 경우)**  
> 터미널에서 `python3 --version` 입력 시 설치 안내 창이 뜨면 **설치**를 누르거나, [python.org](https://www.python.org/downloads/macos/) 에서 macOS용 Python 3를 먼저 설치해 주세요.

> **최초 실행 시 보안 경고("확인되지 않은 개발자")가 뜨는 경우**  
> `시스템 설정 → 개인정보 보호 및 보안` 하단에서 **`확인 없이 열기`** 를 한 번만 눌러주시면 이후에는 바로 실행됩니다.

---

## 방법 2. 빌드 없이 바로 실행해보기

```bash
python3 -m pip install -r requirements.txt
python3 main.py
```
