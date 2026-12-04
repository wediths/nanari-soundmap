#!/bin/zsh -i
# 새 곡 소리 분석 · 가사 채점 실행 (더블클릭으로 엽니다)
# 곡 번호를 물어본 뒤 pipeline/add_song.py 를 실행합니다. 자세한 설명은 add_song.py 맨 위에 있습니다.
# -i: ~/.zshrc 를 읽어 OPENROUTER_API_KEY 같은 환경 변수를 그대로 씁니다.

HERE="${0:A:h}"                       # nanari-soundmap/pipeline
REPO="${HERE:h}"                      # nanari-soundmap
PY="${REPO:h}/음악 큐레이션 프리뷰/.venv/bin/python"

cd "$REPO" || exit 1
# 분석 도구들이 내는 긴 안내 문구를 줄임
export TF_CPP_MIN_LOG_LEVEL=3 GLOG_minloglevel=3 TRANSFORMERS_VERBOSITY=error PYTHONWARNINGS=ignore
if [[ ! -x "$PY" ]]; then
  echo "분석 도구(파이썬 가상환경)를 찾지 못했습니다: $PY"
  read -r "?엔터를 누르면 창을 닫습니다."
  exit 1
fi

echo "NANARI SOUND MAP 곡 추가"
echo "관리자 '곡 목록' 탭의 추가 후보에서 곡 번호를 확인합니다."
echo
while true; do
  read -r "SID?곡 번호(끝내려면 엔터): "
  [[ -z "$SID" ]] && break
  if [[ ! "$SID" =~ '^[0-9]+$' ]]; then
    echo "숫자만 입력합니다."
    continue
  fi
  "$PY" pipeline/add_song.py "$SID"
  echo
done
