#!/bin/bash
# Двойной клик запускает «Говорящее лицо» (локальный мозг на Ollama)
cd "$(dirname "$0")"
OB="/Applications/Ollama.app/Contents/Resources/ollama"

# 1) поднять Ollama, если ещё не запущена
if ! curl -s --max-time 2 http://localhost:11434/api/tags >/dev/null 2>&1; then
  echo "Запускаю Ollama…"
  "$OB" serve >/tmp/ollama.log 2>&1 &
  for i in $(seq 1 20); do
    curl -s --max-time 2 http://localhost:11434/api/tags >/dev/null 2>&1 && break
    sleep 1
  done
fi

# 2) убедиться, что модель скачана
if ! "$OB" list 2>/dev/null | grep -q "qwen2.5:7b"; then
  echo "Скачиваю модель qwen2.5:7b (один раз, ~4.7 ГБ)…"
  "$OB" pull qwen2.5:7b
fi

echo "Открой http://localhost:8791"
python3 server.py
