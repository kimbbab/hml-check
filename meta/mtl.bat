@echo off
cd /d "%~dp0"
echo 12/17 나머지 단원(삼각비 뺀 다른 의견 2,965문항) 다시: 매쓰티어 유형 라이트 1-1~3-2 참고, Codex B 계정 GPT-6.3 Astra high
echo 의견만 엑셀로(매쓰티어의견_날짜.xlsx). 메타검토.xlsx·CMS 안 바꿈. 멈추면 다시 실행하면 이어서 합니다.
if not exist "메타검사_작업\매쓰티어\묶음_01.json" python 메타검사.py 매쓰티어준비 --크기 25 --원본 전수의견_1217_0835.xlsx
python 메타검사.py 실행 --매쓰티어 --B D:\codex_B --A안씀 --모델 gpt-6.3-astra --강도 high --창 3 --한도대기 60
pause
