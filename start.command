#!/bin/bash
# Двойной клик запускает сервер «Говорящее лицо»
cd "$(dirname "$0")"
echo "Открой http://localhost:8770 в браузере (Chrome)"
python3 server.py
