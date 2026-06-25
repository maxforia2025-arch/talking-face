#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Говорящее лицо — РЕЖИМ ЭКЗАМЕНАТОРА (только умный режим, Claude).

Идея:
  • Ты даёшь ТЕКСТ-ИНФОРМАЦИЮ.
  • Лицо САМО задаёт тебе вопросы по этому тексту (голосом).
  • Ответил верно → похвала и новый вопрос.
  • Ответил неверно → наводящий уточняющий вопрос (ещё попытка).
  • Снова неверно → лицо называет правильный ответ и переходит к новому вопросу.

Локально:
    python3 server.py        →  http://localhost:8791

На Render (публично): bind 0.0.0.0:$PORT, ключ и пароль — через переменные окружения:
    ANTHROPIC_API_KEY=sk-ant-...      (обязательно)
    APP_PASSWORD=...                  (вход по паролю, чтобы URL не был открыт всем)
    LLM_MODEL=claude-opus-4-8         (необязательно)
"""

import json
import os
import re
import hashlib
import hmac
import http.server
import socketserver
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", "8791"))
HOST = os.environ.get("HOST") or ("0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1")
ENV_FILE = ROOT / ".env"


# ----------------------------------------------------------------------------
# Конфигурация / ключи
# ----------------------------------------------------------------------------
def _load_env():
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

# Провайдер «мозга»: ollama (локально, бесплатно) или anthropic (Claude по ключу)
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "ollama").strip().lower()
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b").strip()

ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-opus-4-8").strip()
APP_PASSWORD = os.environ.get("APP_PASSWORD", "").strip()  # если задан — нужен вход
_sdk_client = None


def current_model():
    return OLLAMA_MODEL if LLM_PROVIDER == "ollama" else LLM_MODEL


def _ollama_alive():
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def brain_ready():
    """Готов ли движок отвечать."""
    if LLM_PROVIDER == "ollama":
        return _ollama_alive()
    return bool(ANTHROPIC_KEY)


def _init_client():
    global _sdk_client
    _sdk_client = None
    if ANTHROPIC_KEY:
        try:
            import anthropic  # type: ignore

            _sdk_client = anthropic.Anthropic(api_key=ANTHROPIC_KEY)
        except Exception:
            _sdk_client = None


_init_client()


def set_key(key):
    """Сохраняет ключ в память и в .env (для локального запуска)."""
    global ANTHROPIC_KEY
    ANTHROPIC_KEY = (key or "").strip()
    _init_client()
    try:
        lines = []
        if ENV_FILE.exists():
            lines = [
                l for l in ENV_FILE.read_text(encoding="utf-8").splitlines()
                if not l.strip().startswith("ANTHROPIC_API_KEY")
            ]
        lines.append(f"ANTHROPIC_API_KEY={ANTHROPIC_KEY}")
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.chmod(ENV_FILE, 0o600)
    except Exception as e:
        print("[.env write error]", repr(e))
    return bool(ANTHROPIC_KEY)


# ----------------------------------------------------------------------------
# Вызов Claude
# ----------------------------------------------------------------------------
def _ollama_text(system, user):
    body = json.dumps(
        {
            "model": OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.4},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL + "/api/chat",
        data=body,
        headers={"content-type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise RuntimeError(
            "Локальная модель (Ollama) недоступна — запущена ли она? "
            + str(getattr(e, "reason", e))
        )
    return (data.get("message") or {}).get("content", "").strip()


def _llm_text(system, user):
    if LLM_PROVIDER == "ollama":
        return _ollama_text(system, user)

    messages = [{"role": "user", "content": user}]
    if _sdk_client is not None:
        resp = _sdk_client.messages.create(
            model=LLM_MODEL, max_tokens=500, system=system, messages=messages
        )
        return "".join(b.text for b in resp.content if b.type == "text").strip()

    body = json.dumps(
        {"model": LLM_MODEL, "max_tokens": 500, "system": system, "messages": messages}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "content-type": "application/json",
            "x-api-key": ANTHROPIC_KEY,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # Anthropic кладёт настоящую причину в тело ответа — достаём её
        try:
            err = json.loads(e.read().decode("utf-8"))
            msg = (err.get("error") or {}).get("message") or err.get("message") or str(e)
        except Exception:
            msg = str(e)
        raise RuntimeError(f"{e.code}: {msg}")
    return "".join(
        p.get("text", "") for p in data.get("content", []) if p.get("type") == "text"
    ).strip()


def _parse_json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def smart_question(text, asked):
    system = (
        "Ты — доброжелательный преподаватель-экзаменатор. По данному тексту придумай "
        "ОДИН короткий и конкретный вопрос, проверяющий понимание текста; правильный "
        "ответ должен содержаться в тексте. Не повторяй уже заданные вопросы. "
        "Верни СТРОГО JSON без markdown: "
        '{"question": "вопрос", "answer": "краткий правильный ответ"}'
    )
    asked_block = "\n".join(f"- {a}" for a in asked) or "(пока ничего)"
    user = f"ТЕКСТ:\n{text}\n\nУЖЕ ЗАДАНО:\n{asked_block}"
    d = _parse_json(_llm_text(system, user)) or {}
    q = (d.get("question") or "").strip()
    if not q:
        raise ValueError("no question")
    return {"question": q, "answer": (d.get("answer") or "").strip()}


def smart_check(text, question, ref, user_answer, attempt):
    system = (
        "Ты — доброжелательный преподаватель. Проверь устный ответ ученика на вопрос по "
        "тексту. Верни СТРОГО JSON без markdown:\n"
        '{"correct": true|false, "action": "next"|"retry"|"reveal", '
        '"feedback": "что сказать ученику вслух", "correct_answer": "..."}\n'
        "Правила:\n"
        '- Ответ по сути верный → correct=true, action="next", feedback — короткая похвала.\n'
        '- Неверный и НОМЕР ПОПЫТКИ = 1 → correct=false, action="retry", feedback — '
        "НАВОДЯЩИЙ уточняющий вопрос или подсказка; НЕ называй правильный ответ.\n"
        '- Неверный и НОМЕР ПОПЫТКИ = 2 → correct=false, action="reveal", '
        'feedback начинается со слов «Правильный ответ: …» и кратко поясняет; '
        "correct_answer заполни.\n"
        "Говори вживую по-русски, 1–2 предложения, без markdown."
    )
    user = (
        f"ТЕКСТ:\n{text}\n\nВОПРОС: {question}\nЭТАЛОННЫЙ ОТВЕТ: {ref}\n"
        f"ОТВЕТ УЧЕНИКА: {user_answer}\nНОМЕР ПОПЫТКИ: {attempt}"
    )
    d = _parse_json(_llm_text(system, user)) or {}
    correct = bool(d.get("correct"))
    action = d.get("action") or (
        "next" if correct else ("reveal" if attempt >= 2 else "retry")
    )
    ca = (d.get("correct_answer") or ref or "").strip()
    feedback = (d.get("feedback") or "").strip()
    if not feedback:
        if correct:
            feedback = "Верно!"
        elif action == "reveal":
            feedback = f"Правильный ответ: {ca}."
        else:
            feedback = "Не совсем, подумай ещё."
    return {
        "correct": correct,
        "action": action,
        "feedback": feedback,
        "correct_answer": ca if action == "reveal" else None,
    }


# ----------------------------------------------------------------------------
# Диспетчеры (только умный режим)
# ----------------------------------------------------------------------------
def make_question(text, asked):
    text = (text or "").strip()
    if not text:
        return {"error": "empty_text"}
    if LLM_PROVIDER == "anthropic" and not ANTHROPIC_KEY:
        return {"error": "need_key"}
    try:
        q = smart_question(text, asked or [])
        q["mode"] = "smart"
        return q
    except Exception as e:
        print("[LLM question error]", repr(e))
        return {"error": "llm_error", "detail": str(e)}


def check_answer(text, question, ref, user_answer, attempt):
    if LLM_PROVIDER == "anthropic" and not ANTHROPIC_KEY:
        return {"error": "need_key"}
    try:
        r = smart_check((text or "").strip(), question, ref, user_answer, int(attempt or 1))
        r["mode"] = "smart"
        return r
    except Exception as e:
        print("[LLM check error]", repr(e))
        return {"error": "llm_error", "detail": str(e)}


# ----------------------------------------------------------------------------
# Вход по паролю (активен, только если задан APP_PASSWORD)
# ----------------------------------------------------------------------------
_SALT = "::talkingface"


def _token():
    return hashlib.sha256((APP_PASSWORD + _SALT).encode("utf-8")).hexdigest()


_LOGIN_PAGE = """<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Вход</title>
<style>body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
background:linear-gradient(160deg,#0f1226,#1b1f3b);font-family:-apple-system,Segoe UI,Roboto,sans-serif}
form{background:#20264a;border:1px solid #33407a;border-radius:18px;padding:28px;width:300px;
display:flex;flex-direction:column;gap:12px;color:#eef1ff;box-shadow:0 20px 60px rgba(0,0,0,.4)}
h2{margin:0 0 4px;font-size:19px}input{background:#171c3a;border:1px solid #33407a;border-radius:10px;
padding:11px;color:#eef1ff;font-size:15px}button{background:linear-gradient(90deg,#6ea8ff,#9b6bff);
border:none;border-radius:10px;padding:11px;font-weight:700;color:#0c1020;font-size:15px;cursor:pointer}
.err{color:#ffb454;font-size:13px;min-height:16px}</style></head>
<body><form method="POST" action="/login"><h2>🎓 Говорящее лицо</h2>
<div class="err">__ERR__</div>
<input type="password" name="password" placeholder="Пароль" autofocus autocomplete="current-password"/>
<button type="submit">Войти</button></form></body></html>"""


# ----------------------------------------------------------------------------
# HTTP-сервер
# ----------------------------------------------------------------------------
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, name):
        path = (ROOT / name).resolve()
        if not str(path).startswith(str(ROOT)) or not path.is_file():
            self._send(404, "not found", "text/plain; charset=utf-8")
            return
        ctype = _CONTENT_TYPES.get(path.suffix, "application/octet-stream")
        self._send(200, path.read_bytes(), ctype)

    # ---- авторизация ----
    def _authed(self):
        if not APP_PASSWORD:
            return True
        for part in self.headers.get("Cookie", "").split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                if k == "tf_auth" and hmac.compare_digest(v, _token()):
                    return True
        return False

    def _login_page(self, err=""):
        self._send(200, _LOGIN_PAGE.replace("__ERR__", err), "text/html; charset=utf-8")

    def do_GET(self):
        if not self._authed():
            self._login_page()
            return
        if self.path in ("/", "/index.html"):
            self._serve_file("index.html")
        elif self.path == "/api/status":
            ready = brain_ready()
            self._send(
                200,
                json.dumps(
                    {
                        "smart": ready,
                        "provider": LLM_PROVIDER,
                        "model": current_model() if ready else None,
                    }
                ),
            )
        else:
            self._serve_file(self.path.lstrip("/").split("?")[0])

    def do_POST(self):
        # вход
        if self.path == "/login":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            pw = (urllib.parse.parse_qs(raw).get("password", [""])[0]).strip()
            if APP_PASSWORD and hmac.compare_digest(pw, APP_PASSWORD):
                self._send(
                    302, "", "text/html; charset=utf-8",
                    extra=[
                        ("Set-Cookie", f"tf_auth={_token()}; Path=/; Max-Age=2592000; SameSite=Lax"),
                        ("Location", "/"),
                    ],
                )
            else:
                self._login_page("Неверный пароль")
            return

        if not self._authed():
            self._send(401, json.dumps({"error": "unauthorized"}))
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception:
            self._send(400, json.dumps({"error": "bad json"}))
            return

        if self.path == "/api/key":
            ok = set_key(payload.get("key", ""))
            self._send(200, json.dumps({"ok": ok, "smart": ok}))
            return
        if self.path == "/api/question":
            result = make_question(payload.get("text", ""), payload.get("asked", []))
        elif self.path == "/api/check":
            result = check_answer(
                payload.get("text", ""),
                payload.get("question", ""),
                payload.get("answer", ""),
                payload.get("user_answer", ""),
                payload.get("attempt", 1),
            )
        else:
            self._send(404, json.dumps({"error": "not found"}))
            return
        self._send(200, json.dumps(result, ensure_ascii=False))


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    print("=" * 56)
    print("  Говорящее лицо — экзаменатор")
    if LLM_PROVIDER == "ollama":
        print(f"  Движок: Ollama (локально, бесплатно) · {OLLAMA_MODEL}")
        print(f"  Ollama: {'работает ✅' if _ollama_alive() else 'НЕ запущена ❌'}")
    else:
        print(f"  Движок: Claude · {LLM_MODEL}")
        print(f"  Ключ:  {'есть' if ANTHROPIC_KEY else 'НЕТ — вставь в приложении / env'}")
    print(f"  Пароль входа: {'включён 🔒' if APP_PASSWORD else 'выключен (открытый доступ)'}")
    print(f"  Слушаю:  http://{HOST}:{PORT}")
    print("  Остановить: Ctrl+C")
    print("=" * 56)
    with Server((HOST, PORT), Handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nПока!")


if __name__ == "__main__":
    main()
