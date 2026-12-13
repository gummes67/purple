# -*- coding: utf-8 -*-
"""
ChatGPT Purple — локальный ассистент.
Чат (Groq или Claude), калькулятор, погода (Open-Meteo), время/дата
и генерация картинок (Cloudflare Workers AI).

Запуск: выполните файл (в Pydroid 3 — кнопка ▶). Браузер откроется сам.
Сторонние библиотеки не нужны.

Ключи впишите в блок «ВСТАВЬТЕ КЛЮЧИ СЮДА» чуть ниже (между кавычками).
Необязательно: можно вместо этого положить рядом файл config.json или задать
переменные окружения — они важнее значений в коде.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ast
import base64
import datetime
import hashlib
import hmac
import html
import json
import operator
import os
import random
import re
import secrets
import signal
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

# На Render порт задаёт сам хостинг (переменная PORT) — тогда сервер публичный и
# закрыт паролем ACCESS_PASSWORD. Локально (Pydroid) всё работает как раньше.
PUBLIC = bool(os.environ.get("PORT")) or os.environ.get("PUBLIC") == "1"
HOST = "0.0.0.0" if PUBLIC else "127.0.0.1"
PORT = int(os.environ.get("PORT") or 8080)
ACCESS_PASSWORD = os.environ.get("ACCESS_PASSWORD", "")
LOCAL_HOSTS = ("127.0.0.1", "localhost")
MAX_BODY = 200_000  # максимальный размер запроса от страницы, байт
UA = "Mozilla/5.0 (Linux; Android) phone-assistant/2.0"

# ---------- Настройки и ключи ----------
# ===================== ВСТАВЬТЕ КЛЮЧИ СЮДА (между кавычками) =====================
MY_GROQ_API_KEY = ""
MY_CLOUDFLARE_ACCOUNT_ID = ""
MY_CLOUDFLARE_API_TOKEN = ""
MY_ANTHROPIC_API_KEY = ""   # необязательно: запасной вариант, если Groq не ответит
# ==================================================================================

try:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    BASE_DIR = os.getcwd()
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

CONFIG_DEFAULTS = {
    "GROQ_API_KEY": MY_GROQ_API_KEY.strip(),
    "GROQ_MODEL": "openai/gpt-oss-120b",
    "CLOUDFLARE_ACCOUNT_ID": MY_CLOUDFLARE_ACCOUNT_ID.strip(),
    "CLOUDFLARE_API_TOKEN": MY_CLOUDFLARE_API_TOKEN.strip(),
    "CLOUDFLARE_IMAGE_MODEL": "@cf/black-forest-labs/flux-1-schnell",
    "ANTHROPIC_API_KEY": MY_ANTHROPIC_API_KEY.strip(),
    "ANTHROPIC_MODEL": "claude-sonnet-5-5",
}


def load_config():
    cfg = dict(CONFIG_DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for k in cfg:
                v = data.get(k)
                if isinstance(v, str) and v.strip():
                    cfg[k] = v.strip()
    except FileNotFoundError:
        pass  # config.json необязателен
    except (OSError, ValueError) as e:
        print("Не удалось прочитать config.json:", e)
    for k in cfg:  # переменные окружения важнее файла
        v = os.environ.get(k)
        if v and v.strip():
            cfg[k] = v.strip()
    return cfg


_cfg = load_config()
GROQ_API_KEY = _cfg["GROQ_API_KEY"]
GROQ_MODEL = _cfg["GROQ_MODEL"]
CLOUDFLARE_ACCOUNT_ID = _cfg["CLOUDFLARE_ACCOUNT_ID"]
CLOUDFLARE_API_TOKEN = _cfg["CLOUDFLARE_API_TOKEN"]
CLOUDFLARE_IMAGE_MODEL = _cfg["CLOUDFLARE_IMAGE_MODEL"]
ANTHROPIC_API_KEY = _cfg["ANTHROPIC_API_KEY"]
ANTHROPIC_MODEL = _cfg["ANTHROPIC_MODEL"]

SYSTEM = ("Ты дружелюбный ассистент. Отвечай кратко, на языке пользователя. "
          "Можно использовать простую разметку: **жирный**, `код`, блоки кода.")


HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover, interactive-widget=resizes-content">
<meta name="theme-color" content="#08080b">
<title>ChatGPT Purple</title>
<style>
:root{
 --bg:#100b18;--bg2:#171020;--sidebar:#0c0912;--panel:#21182c;
 --border:#3a2b49;--hover:#2a1e37;--text:#f4eff8;--muted:#b2a7bd;
 --accent:#a879ff;--accent2:#7544c6;
}
*{box-sizing:border-box;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
body{margin:0;background:radial-gradient(ellipse at 52% 42%,#241333 0%,#150d20 48%,#0b0811 100%);color:var(--text);overflow:hidden}
button{font:inherit;color:inherit}
::-webkit-scrollbar{width:7px}::-webkit-scrollbar-thumb{background:#51405f;border-radius:10px}
.app{height:100dvh;width:100%;display:flex;overflow:hidden}
.sidebar{width:276px;min-width:276px;background:rgba(10,8,15,.97);border-right:1px solid rgba(190,150,255,.09);padding:18px 14px 14px;display:flex;flex-direction:column;z-index:5}
.side-head{display:flex;align-items:center;justify-content:space-between;padding:8px 9px 27px}
.brand{font-size:23px;font-weight:650;letter-spacing:-.8px}
.search-btn,.round-btn{width:44px;height:44px;border-radius:50%;border:1px solid #4b3c58;background:#241c2d;display:grid;place-items:center;cursor:pointer;transition:.2s}
.search-btn:hover,.round-btn:hover{background:#342442;transform:scale(1.04)}
.search-btn svg,.round-btn svg{width:22px;height:22px;stroke:currentColor;fill:none;stroke-width:2}
.side-link{height:53px;display:flex;align-items:center;gap:16px;padding:0 13px;border-radius:10px;color:#e9e2ef;font-size:16px;font-weight:550;cursor:pointer;transition:.2s}
.side-link:hover,.side-link.selected{background:var(--hover)}
.side-link svg{width:23px;height:23px;stroke:currentColor;fill:none;stroke-width:2;flex-shrink:0}
.divider{height:1px;background:#40334a;margin:22px 9px}
.history-list{overflow:auto;flex:1;padding:0 4px}
.history-title{font-size:13px;color:var(--muted);padding:7px 10px 10px}
.history-item{font-size:14px;padding:11px 10px;border-radius:8px;cursor:pointer;color:#e5ddeb}
.history-item:hover{background:var(--hover)}
.side-bottom{display:flex;align-items:center;justify-content:space-between;padding:12px 6px 0}
.new-chat{height:48px;padding:0 18px;border:0;border-radius:28px;background:#7044db;color:white;font-size:15px;font-weight:600;display:flex;align-items:center;gap:10px;cursor:pointer;transition:.2s}
.new-chat:hover{background:#8055ed;transform:scale(1.03)}
.settings-btn{width:46px;height:46px;border-radius:50%;border:1px solid #4b3c58;background:#241c2d;display:grid;place-items:center;cursor:pointer}
.settings-btn svg{width:23px;height:23px;stroke:currentColor;fill:none;stroke-width:2}
.main{min-width:0;flex:1;height:100%;display:flex;flex-direction:column;position:relative}
.topbar{height:74px;min-height:74px;display:flex;align-items:center;justify-content:space-between;padding:0 24px}
.top-left{display:flex;align-items:center;gap:13px}
.menu-btn{width:46px;height:46px;border-radius:50%;border:1px solid #4b3c58;background:#241c2d;display:none;place-items:center;cursor:pointer}
.menu-btn svg{width:24px;height:24px;stroke:currentColor;fill:none;stroke-width:2}
.top-right{width:46px;height:46px;border-radius:50%;border:1px solid #4b3c58;background:#241c2d;display:grid;place-items:center}
.top-right svg{width:23px;height:23px;stroke:currentColor;fill:none;stroke-width:2}
.page{height:100%;display:flex;flex-direction:column;animation:fade .25s ease}
@keyframes fade{from{opacity:0;transform:translateY(7px)}to{opacity:1;transform:translateY(0)}}
.home-content{flex:1;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;padding:20px 18px 25px}
.suggestions{width:100%;max-width:620px;display:flex;flex-direction:column;gap:12px;margin-bottom:30px}
.suggestion{display:flex;align-items:center;gap:17px;padding:8px 4px;color:#d5cbdc;font-size:16px;cursor:pointer;transition:.2s}
.suggestion:hover{color:white;transform:translateX(3px)}
.suggestion svg{width:25px;height:25px;stroke:currentColor;fill:none;stroke-width:1.9;flex-shrink:0}
.composer{width:100%;max-width:700px;min-height:62px;background:rgba(48,39,56,.97);border:1px solid #51445b;border-radius:32px;padding:8px 10px;display:flex;align-items:center;gap:10px;box-shadow:0 8px 35px rgba(0,0,0,.2);transition:.2s}
.composer:focus-within{border-color:#9872c1;box-shadow:0 0 0 2px rgba(168,121,255,.1)}
.circle-icon{width:40px;height:40px;min-width:40px;border:0;background:transparent;border-radius:50%;display:grid;place-items:center;cursor:pointer;color:#f1eaf6;font-size:28px}
.circle-icon:hover{background:#51445b}
textarea{flex:1;min-width:0;resize:none;max-height:130px;min-height:28px;border:0;outline:0;background:transparent;color:var(--text);font-size:16px;line-height:1.5;padding:5px}
textarea::placeholder{color:#b5aabb}
.mic{width:38px;height:40px;border:0;background:transparent;border-radius:50%;display:grid;place-items:center;cursor:pointer}
.mic svg{width:23px;height:23px;stroke:white;fill:none;stroke-width:2}
.voice{width:42px;height:42px;min-width:42px;border:0;border-radius:50%;background:#7549e5;color:white;display:grid;place-items:center;cursor:pointer;transition:.2s}
.voice:hover{background:#8b62f2;transform:scale(1.05)}
.voice svg{width:23px;height:23px;fill:none;stroke:white;stroke-width:2;stroke-linecap:round}
.chat-messages{flex:1;min-height:0;overflow:auto;scroll-behavior:smooth;display:flex;justify-content:center;padding:25px 18px}
.message-inner{width:100%;max-width:760px;display:flex;flex-direction:column;gap:20px;margin:auto 0}
.row{display:flex;width:100%}.row.user{justify-content:flex-end}
@keyframes up{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)}}
.bubble{max-width:80%;padding:12px 17px;border-radius:19px;background:#382747;white-space:pre-wrap;overflow-wrap:anywhere;font-size:15px;line-height:1.65}
.row.bot .bubble{background:transparent;padding:4px 0;max-width:100%}
.gen-img{display:block;margin-top:10px;max-width:100%;width:420px;min-height:200px;border-radius:14px;background:#241c2d;cursor:pointer}
.img-err{margin-top:10px;color:var(--muted);font-size:14px}
.typing{color:var(--muted);font-size:13px;display:flex;gap:5px;align-items:center}
.dot{width:6px;height:6px;border-radius:50%;background:#c5a5ed;animation:pulse 1s infinite}
.dot:nth-child(2){animation-delay:.15s}.dot:nth-child(3){animation-delay:.3s}
@keyframes pulse{0%,80%,100%{opacity:.3;transform:translateY(0)}40%{opacity:1;transform:translateY(-4px)}}
.chat-composer-wrap{padding:10px 18px 24px;display:flex;justify-content:center}
.chat-composer-wrap .composer{max-width:760px}
.panel{width:100%;max-width:760px;margin:30px auto;padding:0 22px}
.title{font-size:25px;font-weight:650;margin-bottom:8px}.subtitle{color:var(--muted);font-size:14px;margin-bottom:25px}
.card{background:rgba(39,29,51,.75);border:1px solid var(--border);border-radius:12px;padding:17px;margin-bottom:12px;transition:.2s}
.card:hover{background:#30213f;transform:translateY(-1px)}
.history-row,.switchrow{display:flex;justify-content:space-between;align-items:center;gap:15px}
.open{background:transparent;border:0;padding:8px 12px;border-radius:8px;cursor:pointer}.open:hover{background:#49365c}
.toggle{width:42px;height:24px;border-radius:20px;background:#55465f;position:relative;cursor:pointer;transition:.2s;flex-shrink:0}
.toggle:after{content:"";position:absolute;width:18px;height:18px;top:3px;left:3px;background:white;border-radius:50%;transition:.2s}
.toggle.on{background:#8b5cf6}.toggle.on:after{left:21px}
.profile{display:flex;align-items:center;gap:16px}.avatar{width:54px;height:54px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(135deg,#a879ff,#6334a5);font-weight:600}
.overlay{display:none}
@media(max-width:760px){
 .sidebar{position:fixed;left:0;top:0;bottom:0;width:min(82vw,320px);min-width:0;transform:translateX(-105%);transition:transform .25s ease;box-shadow:15px 0 45px rgba(0,0,0,.4)}
 body.drawer-open .sidebar{transform:translateX(0)}
 .overlay{display:block;position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:4;opacity:0;pointer-events:none;transition:opacity .25s}
 body.drawer-open .overlay{opacity:1;pointer-events:auto}
 .menu-btn{display:grid}
 .topbar{height:68px;min-height:68px;padding:0 17px}
 .home-content{padding:20px 20px 25px}
 .suggestions{margin-bottom:28px;gap:13px}
 .suggestion{font-size:16px}
 .composer{min-height:60px}
 .chat-composer-wrap{padding-bottom:22px}
}
.history-item{display:flex;align-items:center;justify-content:space-between;gap:8px}
.history-item span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.history-item.current{background:var(--hover)}
.history-item.muted{color:#b2a7bd}
.del{background:transparent;border:0;color:var(--muted);font-size:18px;line-height:1;cursor:pointer;padding:2px 7px;border-radius:6px}
.del:hover{background:#49365c;color:#fff}
.row.fresh{animation:up .28s ease}
.bubble pre{background:#1a1224;border:1px solid #3a2b49;padding:12px;border-radius:10px;overflow:auto;white-space:pre;margin:8px 0}
.bubble code,.bubble pre{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13.5px}
.bubble code{background:#2a1e37;padding:1px 5px;border-radius:5px}
.bubble pre code{background:transparent;padding:0}
.gen-img.loading{display:grid;place-items:center;color:var(--muted);font-size:14px}
.mic.rec{background:#c0392b}
.toast{position:fixed;left:50%;bottom:92px;transform:translateX(-50%) translateY(20px);background:#382747;color:var(--text);padding:10px 16px;border-radius:12px;opacity:0;pointer-events:none;transition:.25s;z-index:20;font-size:14px;max-width:90vw;text-align:center}
.toast.show{opacity:1;transform:translateX(-50%)}
.composer-col{width:100%;max-width:700px;display:flex;flex-direction:column;gap:8px}
.chat-composer-wrap .composer-col{max-width:760px}
.composer-col .composer{max-width:none}
.chat-composer-wrap{padding-bottom:max(22px,env(safe-area-inset-bottom))}
.tray{display:flex;gap:8px;overflow-x:auto;padding:2px 4px}
.chip{display:flex;align-items:center;gap:6px;flex:none;max-width:210px;background:#382747;border:1px solid #51445b;border-radius:14px;padding:5px;font-size:13px}
.chip img{width:34px;height:34px;border-radius:8px;object-fit:cover}
.chip-ic{font-size:22px;width:34px;text-align:center}
.chip-n{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.chip-x{background:transparent;border:0;color:var(--muted);font-size:18px;cursor:pointer;padding:0 6px}
.atts{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px}
.att-th{width:64px;height:64px;border-radius:10px;object-fit:cover}
.att-chip{background:#2a1e37;border-radius:10px;padding:4px 8px;font-size:13px}
.gen-img{width:min(420px,100%);height:auto;max-height:55vh;object-fit:contain}
.gen-img.loading{height:200px}
.chat-composer-wrap{padding-bottom:calc(max(22px,env(safe-area-inset-bottom)) + var(--lift,0px))}
.home-content{padding-bottom:calc(25px + var(--lift,0px))}
.tbl{overflow-x:auto;margin:8px 0}
.tbl table{border-collapse:collapse;font-size:14px;line-height:1.5}
.tbl td,.tbl th{border:1px solid #3a2b49;padding:6px 10px;vertical-align:top;text-align:left}
.tbl th{background:#2a1e37}
.hint{color:var(--muted);font-size:13px;margin-top:4px}
.seg{display:flex;gap:8px;margin-top:12px}
.seg-b{flex:1;padding:10px 0;border-radius:12px;border:1px solid #51445b;background:#30273a;color:inherit;cursor:pointer;font:inherit}
.seg-b.on{background:#7044db;border-color:#7044db}
/* Страница прибита к экрану: не скроллится и не «ползает», внутри прокручивается только чат */
html,body{position:fixed;inset:0;width:100%;height:100%;overflow:hidden;overscroll-behavior:none}
.app{position:fixed;inset:0;width:auto;height:auto}
.chat-messages{overscroll-behavior:contain}
.composer-col,.composer{touch-action:manipulation}

/* Атмосферный интерфейс: мягкое появление, глубина и плавные перемещения */
body{
 background:
  radial-gradient(ellipse at 50% 38%,rgba(91,43,137,.20),transparent 48%),
  radial-gradient(ellipse at 8% 92%,rgba(55,25,91,.18),transparent 42%),
  radial-gradient(ellipse at 92% 8%,rgba(69,36,104,.13),transparent 38%),
  linear-gradient(145deg,#08060d 0%,#100a18 48%,#09070f 100%);
 background-attachment:fixed;
}
body:before{
 content:"";position:fixed;inset:-25%;pointer-events:none;z-index:0;
 background:radial-gradient(circle at 50% 50%,rgba(144,87,210,.075),transparent 34%);
 filter:blur(35px);animation:ambientDrift 22s ease-in-out infinite alternate;
}
@keyframes ambientDrift{0%{transform:translate3d(-3%,1%,0) scale(.94)}100%{transform:translate3d(3%,-2%,0) scale(1.12)}}
.app{z-index:1;animation:appEnter .85s cubic-bezier(.2,.75,.25,1) both}
@keyframes appEnter{from{opacity:0;transform:translateY(12px) scale(.992);filter:blur(5px)}to{opacity:1;transform:none;filter:blur(0)}}
.sidebar{background:rgba(7,6,12,.94);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px)}
.topbar{transition:background .35s ease}
.side-link,.history-item,.card,.suggestion,.search-btn,.round-btn,.settings-btn,.new-chat,.voice,.composer,.bubble{
 transition:background-color .28s ease,border-color .28s ease,box-shadow .35s ease,
 transform .35s cubic-bezier(.2,.75,.25,1),opacity .28s ease;
}
.side-link:hover,.history-item:hover{transform:translateX(4px)}
.card:hover{transform:translateY(-3px);box-shadow:0 12px 30px rgba(0,0,0,.22)}
.composer{background:rgba(27,21,36,.94);border-color:rgba(174,133,220,.28);box-shadow:0 12px 42px rgba(0,0,0,.28),inset 0 1px rgba(255,255,255,.025)}
.composer:focus-within{border-color:rgba(183,139,255,.72);box-shadow:0 0 0 3px rgba(168,121,255,.10),0 14px 45px rgba(0,0,0,.34)}
.page{animation:pageEnter .42s cubic-bezier(.2,.75,.25,1) both}
@keyframes pageEnter{from{opacity:0;transform:translateY(12px) scale(.995);filter:blur(2px)}to{opacity:1;transform:none;filter:blur(0)}}
.suggestion{animation:softRise .55s both}
.suggestion:nth-child(2){animation-delay:.07s}.suggestion:nth-child(3){animation-delay:.14s}
@keyframes softRise{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:translateY(0)}}
.row.fresh{animation:messageEnter .38s cubic-bezier(.2,.75,.25,1) both}
@keyframes messageEnter{from{opacity:0;transform:translateY(13px) scale(.985)}to{opacity:1;transform:none}}
button:active{transform:scale(.97)}
/* SIDEBAR REDESIGN — compact product navigation */
.sidebar{padding:22px 15px 16px!important;background:linear-gradient(180deg,#0b0a10 0%,#09080d 100%)!important;border-right:1px solid rgba(190,165,225,.10)!important}
.side-head{padding:7px 7px 30px!important}
.brand{display:flex;align-items:center;gap:10px;font-size:22px!important;letter-spacing:-.8px}
.brand-mark{width:34px;height:34px;display:grid;place-items:center;border-radius:11px;background:linear-gradient(145deg,#342344,#17121f);border:1px solid #49345f;color:#c6a5f3;box-shadow:0 5px 20px rgba(104,65,151,.18)}
.nav-caption{padding:0 11px 11px;color:#6f6879;font-size:10px;font-weight:750;letter-spacing:1.45px}
.nav-section{display:flex;flex-direction:column;gap:6px;padding:0 2px}
.sidebar .side-link{width:100%;height:64px;padding:8px 10px;display:flex;align-items:center;gap:12px;text-align:left;border:1px solid transparent;background:transparent;color:#bdb7c8;border-radius:13px;cursor:pointer;transition:background .22s ease,border-color .22s ease,transform .22s ease,box-shadow .22s ease}
.sidebar .side-link:hover{background:linear-gradient(100deg,rgba(116,78,157,.16),rgba(255,255,255,.018));border-color:rgba(169,131,211,.13);transform:translateX(3px)}
.nav-icon{width:39px;height:39px;flex:0 0 39px;display:grid;place-items:center;border-radius:11px;background:#14111a;border:1px solid #27212f;color:#a997bf;transition:all .22s ease}
.nav-icon svg{width:19px;height:19px;stroke:currentColor;fill:none;stroke-width:1.7}
.side-link:hover .nav-icon{color:#d5b8ff;background:#21182c;border-color:#49335e;box-shadow:0 0 18px rgba(132,83,187,.13)}
.nav-copy{min-width:0;display:flex;flex-direction:column;gap:4px;flex:1}
.nav-copy b{font-size:14px;font-weight:620;letter-spacing:.05px;color:#e2ddea}
.nav-copy small{font-size:11px;font-weight:450;color:#777181;white-space:nowrap}
.nav-arrow{font-size:15px;color:#5f566b;opacity:0;transform:translateX(-4px);transition:.2s}
.side-link:hover .nav-arrow{opacity:1;transform:translateX(0);color:#b99add}
.sidebar .divider{margin:20px 8px 14px;background:linear-gradient(90deg,transparent,#30283a,transparent)}
.history-title{padding:7px 10px 12px;text-transform:uppercase;letter-spacing:1.15px;font-size:10px;font-weight:700;color:#6f6879}
.history-item{min-height:39px;padding:9px 10px;border-radius:10px;font-size:12px;color:#aaa3b5}
.side-bottom{padding:12px 4px 2px}
.new-chat{height:45px!important;padding:0 16px!important;border-radius:12px!important;background:linear-gradient(135deg,#342344,#21182d)!important;border:1px solid #49365b!important;box-shadow:inset 0 1px rgba(255,255,255,.04),0 8px 22px rgba(0,0,0,.18)!important}
.new-chat:hover{background:linear-gradient(135deg,#443052,#2b2039)!important}
.settings-btn{width:45px;height:45px;border-radius:13px!important}
@media(max-width:760px){.sidebar{padding:20px 14px 15px!important}.nav-caption{padding-top:2px}.sidebar .side-link{height:62px}}

@media(prefers-reduced-motion:reduce){
 *,*:before,*:after{animation-duration:.01ms!important;animation-iteration-count:1!important;scroll-behavior:auto!important;transition-duration:.01ms!important}
}

/* DARK MINIMAL — почти чёрная палитра, спокойный фиолетовый акцент */
:root{
 --bg:#08080b;--bg2:#0d0c11;--sidebar:#09090c;--panel:#111016;
 --border:#24212b;--hover:#191620;--text:#eeedf2;--muted:#898591;
 --accent:#9870d8;--accent2:#7650b5;
}
html,body{background:#08080b!important;color:var(--text)}
body{
 background:
  radial-gradient(ellipse at 50% 48%,rgba(53,35,76,.10),transparent 58%),
  linear-gradient(180deg,#09080c 0%,#07070a 100%)!important;
}
body:before{display:none!important}
.app{background:transparent}
.sidebar{
 background:#09090c!important;border-right:1px solid #1d1b23!important;
 backdrop-filter:none!important;-webkit-backdrop-filter:none!important;
}
.brand{font-size:21px;letter-spacing:-.7px;font-weight:620}
.side-link{color:#bcb9c4;border-radius:8px;font-size:15px}
.side-link:hover,.side-link.selected,.history-item.current{background:#17151d!important;color:#f3f1f7}
.side-link svg{opacity:.78}
.divider{background:#211f27}
.history-title,.hint,.subtitle{color:#85818e}
.history-item{color:#aaa6b2;border-radius:7px}
.history-item:hover{background:#15131a!important}
.new-chat{
 background:#211b2b!important;color:#e8def8!important;border:1px solid #393044;
 box-shadow:none!important;border-radius:9px;font-weight:550
}
.new-chat:hover{background:#2b2238!important}
.search-btn,.round-btn,.settings-btn,.menu-btn,.top-right{
 background:#111016!important;border:1px solid #292631!important;box-shadow:none!important
}
.search-btn:hover,.round-btn:hover,.settings-btn:hover{background:#1a1721!important}
.main{background:transparent}
.topbar{background:transparent}
.home-content{background:transparent}
.suggestion{color:#aaa6b2;font-size:15px}
.suggestion:hover{color:#eeeaf5}
.composer{
 background:#111016!important;border:1px solid #2b2732!important;
 box-shadow:0 10px 34px rgba(0,0,0,.28)!important;border-radius:18px!important
}
.composer:focus-within{
 border-color:#65517f!important;box-shadow:0 0 0 2px rgba(152,112,216,.08)!important
}
textarea::placeholder{color:#77727f}
.circle-icon{color:#b7b1c0}
.circle-icon:hover{background:#201b29}
.voice{
 background:#7650b5!important;box-shadow:none!important
}
.voice:hover{background:#8661c3!important}
.bubble{background:#211b2a!important;border:1px solid #30283a}
.row.bot .bubble{background:transparent!important;border:0}
.panel{color:var(--text)}
.card{
 background:#100f14!important;border:1px solid #25222b!important;
 border-radius:10px!important;box-shadow:none!important
}
.card:hover{background:#141219!important;box-shadow:none!important;transform:translateY(-1px)}
.open:hover,.del:hover{background:#201b29!important}
.toggle{background:#38343f}
.toggle.on{background:#7650b5}
.avatar{background:#30253e!important}
.bubble pre{background:#0b0a0e!important;border-color:#28232f}
.bubble code{background:#211b2a}
.tbl td,.tbl th{border-color:#292530}
.tbl th{background:#17141d}
.seg-b{background:#111016;border-color:#302b37}
.seg-b.on{background:#7650b5;border-color:#7650b5}
.toast{background:#211b2a;border:1px solid #393044;box-shadow:none}
.overlay{background:rgba(0,0,0,.72)!important}
@media(max-width:760px){
 .sidebar{background:#09090c!important;box-shadow:12px 0 35px rgba(0,0,0,.55)!important}
}


/* LIVING PURPLE — атмосферный главный экран */
.app{isolation:isolate;position:relative;}
.app:before{content:"";position:fixed;z-index:-1;pointer-events:none;width:540px;height:540px;left:50%;top:38%;transform:translate(-50%,-50%);border-radius:50%;background:radial-gradient(circle,rgba(112,66,170,.19) 0%,rgba(76,43,118,.10) 34%,transparent 70%);filter:blur(20px);animation:nebulaBreath 9s ease-in-out infinite alternate}
.app:after{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:.32;background-image:radial-gradient(1px 1px at 12% 18%,rgba(224,203,255,.65) 50%,transparent 100%),radial-gradient(1px 1px at 78% 22%,rgba(224,203,255,.5) 50%,transparent 100%),radial-gradient(1.5px 1.5px at 88% 72%,rgba(190,153,255,.55) 50%,transparent 100%),radial-gradient(1px 1px at 26% 81%,rgba(224,203,255,.45) 50%,transparent 100%),radial-gradient(1px 1px at 58% 12%,rgba(224,203,255,.45) 50%,transparent 100%);animation:starDrift 24s linear infinite alternate}
@keyframes nebulaBreath{from{opacity:.55;scale:.88}to{opacity:1;scale:1.12}}
@keyframes starDrift{from{transform:translate3d(-5px,0,0)}to{transform:translate3d(7px,-12px,0)}}
.home-content{justify-content:center;gap:24px;padding-top:8px;padding-bottom:calc(24px + var(--lift,0px))}
.welcome-stage{width:min(100%,760px);min-height:clamp(300px,43vh,420px);position:relative;display:flex;align-items:center;justify-content:center;isolation:isolate;overflow:hidden;border:1px solid rgba(177,139,225,.12);border-radius:28px;background:linear-gradient(145deg,rgba(26,19,36,.68),rgba(11,10,16,.30) 62%,rgba(33,20,47,.42));box-shadow:inset 0 1px rgba(255,255,255,.035),0 25px 80px rgba(0,0,0,.18);animation:stageReveal 1s cubic-bezier(.2,.8,.2,1) both}
.welcome-stage:before{content:"";position:absolute;inset:0;z-index:-1;background:radial-gradient(ellipse at 50% 32%,rgba(129,78,190,.18),transparent 48%),linear-gradient(115deg,transparent 20%,rgba(255,255,255,.025) 48%,transparent 72%);animation:stageShimmer 12s ease-in-out infinite alternate}
@keyframes stageReveal{from{opacity:0;transform:translateY(22px) scale(.97);filter:blur(8px)}to{opacity:1;transform:none;filter:blur(0)}}
@keyframes stageShimmer{from{transform:translateX(-8%);opacity:.45}to{transform:translateX(8%);opacity:.9}}
.welcome-orbit{position:absolute;left:50%;top:34%;border:1px solid rgba(185,147,237,.18);border-radius:50%;pointer-events:none}
.orbit-one{width:230px;height:82px;transform:translate(-50%,-50%) rotate(-24deg);animation:orbitSpin 19s linear infinite}
.orbit-two{width:260px;height:104px;transform:translate(-50%,-50%) rotate(55deg);border-color:rgba(143,103,203,.18);animation:orbitSpin 27s linear infinite reverse}
@keyframes orbitSpin{from{rotate:0deg}to{rotate:360deg}}
.welcome-core{position:absolute;top:13%;left:50%;width:112px;height:112px;transform:translateX(-50%);border-radius:50%;display:grid;place-items:center;background:radial-gradient(circle at 34% 28%,#8f69bd 0%,#4d326c 32%,#1b1426 68%,#100d17 100%);box-shadow:0 0 35px rgba(143,91,205,.28),inset -12px -14px 28px rgba(0,0,0,.48),inset 3px 3px 12px rgba(255,255,255,.16);animation:coreFloat 5s ease-in-out infinite}
.welcome-core:before{content:"";position:absolute;inset:-9px;border:1px solid rgba(188,153,235,.22);border-radius:50%;box-shadow:0 0 28px rgba(143,91,205,.12)}
.core-glow{position:absolute;width:46px;height:46px;border-radius:50%;background:#c9a9f5;filter:blur(23px);opacity:.65;animation:corePulse 3.8s ease-in-out infinite}
.core-mark{position:relative;color:#f0e5ff;font-size:39px;text-shadow:0 0 20px rgba(224,196,255,.8);animation:markTurn 18s linear infinite}
@keyframes coreFloat{0%,100%{margin-top:0}50%{margin-top:-12px}}
@keyframes corePulse{0%,100%{transform:scale(.8);opacity:.45}50%{transform:scale(1.35);opacity:.85}}
@keyframes markTurn{to{transform:rotate(360deg)}}
.float-chip{position:absolute;padding:9px 13px;border:1px solid rgba(189,154,230,.2);border-radius:30px;background:rgba(17,13,24,.72);color:#c9b9dc;font-size:12px;letter-spacing:.2px;box-shadow:0 8px 28px rgba(0,0,0,.2);backdrop-filter:blur(8px);animation:chipFloat 6s ease-in-out infinite}
.chip-a{top:23%;left:13%;animation-delay:-1s}.chip-b{top:30%;right:12%;animation-delay:-3s}.chip-c{top:54%;right:19%;animation-delay:-4.5s}
@keyframes chipFloat{0%,100%{transform:translateY(0) rotate(-2deg)}50%{transform:translateY(-11px) rotate(2deg)}}
.welcome-copy{position:absolute;left:20px;right:20px;bottom:30px;text-align:center;animation:copyReveal .9s .18s both}
@keyframes copyReveal{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
.welcome-eyebrow{font-size:10px;letter-spacing:3px;color:#a98acb;font-weight:650;display:flex;align-items:center;justify-content:center;gap:9px;margin-bottom:10px}
.welcome-eyebrow i{width:6px;height:6px;border-radius:50%;background:#b78ae9;box-shadow:0 0 12px #a879ff;animation:statusBlink 2s infinite}
@keyframes statusBlink{50%{opacity:.35;box-shadow:0 0 3px #a879ff}}
.welcome-copy h1{font-size:clamp(34px,7vw,52px);line-height:1;margin:0;font-weight:650;letter-spacing:-2px;color:#f2edf8}
.welcome-copy h1 span{color:#a77bd6;text-shadow:0 0 24px rgba(167,123,214,.5)}
.welcome-copy p{margin:12px 0 0;color:#9d94a9;font-size:14px;letter-spacing:.1px}
.suggestions{max-width:700px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:0}
.suggestion{min-height:58px;padding:11px 13px;border:1px solid rgba(174,139,213,.13);border-radius:14px;background:rgba(17,14,23,.55);font-size:13px;gap:9px;color:#b8afc3}
.suggestion svg{width:20px;height:20px;color:#a887cb}
.suggestion:hover{background:rgba(47,32,64,.68);border-color:rgba(174,139,213,.32);transform:translateY(-3px)}
.composer{backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);background:rgba(18,15,25,.88)!important;border-color:rgba(176,139,218,.23)!important;box-shadow:0 16px 50px rgba(0,0,0,.38),inset 0 1px rgba(255,255,255,.035)!important}
@media(max-width:760px){.home-content{justify-content:center;gap:18px;padding:10px 15px calc(18px + var(--lift,0px))}.welcome-stage{min-height:clamp(285px,42vh,360px);border-radius:22px}.welcome-core{width:92px;height:92px;top:12%}.orbit-one{width:190px}.orbit-two{width:220px}.chip-a{left:5%;top:24%}.chip-b{right:4%;top:32%}.chip-c{right:8%;top:54%}.welcome-copy{bottom:24px}.suggestions{grid-template-columns:1fr;gap:7px}.suggestion{min-height:45px;padding:8px 12px}.suggestion:nth-child(3){display:none}}
@media(max-height:680px) and (min-width:761px){.welcome-stage{min-height:265px}.welcome-core{width:78px;height:78px;top:10%}.welcome-copy{bottom:18px}.home-content{gap:13px}}
@media(prefers-reduced-motion:reduce){.app:before,.app:after,.welcome-stage,.welcome-orbit,.welcome-core,.core-glow,.core-mark,.float-chip,.welcome-copy,.welcome-eyebrow i{animation:none!important}}



/* PURPLE — product-led home, editorial typography and restrained motion */
.brand{display:flex;align-items:center;gap:9px;font-size:20px!important;letter-spacing:-.8px!important;color:#f2edf8}
.brand-mark{display:grid;place-items:center;width:27px;height:27px;border-radius:8px;background:linear-gradient(145deg,#9b72d1,#50366f);color:#fff;font-size:16px;box-shadow:0 4px 18px rgba(121,79,169,.25)}
.home-content{width:100%;max-width:1120px;margin:0 auto;justify-content:center!important;gap:0!important;padding:clamp(18px,4vh,42px) clamp(18px,4vw,54px) calc(20px + var(--lift,0px))!important;overflow-y:auto;}
.hero-layout{width:100%;min-height:clamp(250px,39vh,350px);display:grid;grid-template-columns:1.08fr .92fr;align-items:center;gap:24px;position:relative;margin:0 0 clamp(22px,4vh,38px);}
.hero-copy{position:relative;z-index:2;padding:12px 0 12px 2px;animation:copyIn .8s cubic-bezier(.2,.8,.2,1) both}
.hero-kicker{display:flex;align-items:center;gap:9px;color:#a99bb9;font-size:10px;font-weight:700;letter-spacing:2.2px;margin-bottom:22px}
.hero-kicker i{font-style:normal;color:#51475d}
.live-dot{width:7px;height:7px;border-radius:50%;background:#ad8bdb;box-shadow:0 0 13px rgba(173,139,219,.8);animation:livePulse 2.8s ease-in-out infinite}
.hero-copy h1{font-size:clamp(34px,5.2vw,62px);line-height:1.06;letter-spacing:-2.8px;font-weight:640;margin:0;color:#f3eff7}
.hero-copy h1 em{font-style:normal;color:#a987d1}
.hero-description{max-width:440px;margin:19px 0 25px;color:#9c95a7;font-size:clamp(13px,1.35vw,15px);line-height:1.75}
.hero-proof{display:flex;gap:22px;flex-wrap:wrap}
.hero-proof span{font-size:9px;letter-spacing:1.35px;color:#777080;font-weight:650}
.hero-proof b{color:#b69ad8;font-size:10px;margin-right:6px;font-weight:700}
.hero-art{height:100%;min-height:260px;position:relative;isolation:isolate;overflow:hidden;border:1px solid rgba(167,133,205,.12);border-radius:22px;background:radial-gradient(ellipse at 50% 48%,rgba(92,57,126,.22),transparent 48%),linear-gradient(145deg,#14101b,#0c0b11 70%);box-shadow:inset 0 1px rgba(255,255,255,.035),0 25px 70px rgba(0,0,0,.22);animation:artReveal 1s .08s both}
.art-grid{position:absolute;inset:0;opacity:.24;background-image:linear-gradient(rgba(173,145,205,.10) 1px,transparent 1px),linear-gradient(90deg,rgba(173,145,205,.10) 1px,transparent 1px);background-size:34px 34px;mask-image:radial-gradient(ellipse at center,#000 15%,transparent 82%)}
.art-halo{position:absolute;width:220px;height:220px;left:50%;top:49%;transform:translate(-50%,-50%);border-radius:50%;background:#8056aa;filter:blur(78px);opacity:.22;animation:haloBreath 8s ease-in-out infinite alternate}
.art-ring{position:absolute;left:50%;top:49%;border:1px solid rgba(192,160,226,.22);border-radius:50%;transform:translate(-50%,-50%) rotate(-28deg)}
.ring-a{width:230px;height:92px;animation:ringFloat 15s ease-in-out infinite alternate}
.ring-b{width:190px;height:155px;transform:translate(-50%,-50%) rotate(58deg);border-color:rgba(142,112,181,.2);animation:ringFloat 19s ease-in-out infinite alternate-reverse}
.art-core{position:absolute;left:50%;top:49%;width:102px;height:102px;display:grid;place-items:center;transform:translate(-50%,-50%);border-radius:30px;background:linear-gradient(145deg,#4d3a65,#17121f 72%);border:1px solid rgba(210,185,239,.3);box-shadow:0 0 55px rgba(130,83,175,.2),inset 0 1px rgba(255,255,255,.14);animation:coreHover 6s ease-in-out infinite}
.art-core-inner{position:absolute;inset:10px;border:1px solid rgba(207,178,239,.17);border-radius:23px;background:radial-gradient(circle at 35% 25%,rgba(204,171,239,.18),transparent 62%)}
.art-cross{position:relative;font-size:43px;color:#e7d8f8;text-shadow:0 0 28px rgba(190,153,226,.8)}
.art-card{position:absolute;z-index:2;display:flex;flex-direction:column;gap:7px;padding:12px 14px;border:1px solid rgba(186,157,216,.19);border-radius:11px;background:rgba(17,14,23,.88);box-shadow:0 12px 32px rgba(0,0,0,.28);backdrop-filter:blur(12px)}
.art-card-top{top:16%;left:7%;animation:cardDrift 7s ease-in-out infinite}
.art-card-bottom{right:6%;bottom:14%;animation:cardDrift 8s ease-in-out -3s infinite reverse}
.art-card-label{font-size:8px;letter-spacing:1.6px;color:#9e8ab6}
.art-card b{font-size:11px;color:#e5dced;font-weight:600;letter-spacing:.1px}
.art-card i{font-style:normal;font-size:7px;letter-spacing:1px;color:#8e81a0}
.art-wave{height:19px;display:flex;align-items:center;gap:4px}
.art-wave i{display:block;width:3px;border-radius:4px;background:#a985d0;animation:wave 1.2s ease-in-out infinite alternate}
.art-wave i:nth-child(1),.art-wave i:nth-child(7){height:6px}.art-wave i:nth-child(2),.art-wave i:nth-child(6){height:12px;animation-delay:.2s}.art-wave i:nth-child(3),.art-wave i:nth-child(5){height:17px;animation-delay:.4s}.art-wave i:nth-child(4){height:10px;animation-delay:.1s}
.art-index{position:absolute;right:17px;top:16px;font-size:9px;letter-spacing:1.6px;color:#655a70}
.home-section-head{width:100%;display:flex;justify-content:space-between;align-items:center;margin:0 0 12px;color:#81798c;font-size:9px;font-weight:700;letter-spacing:1.7px}
.home-section-head span:last-child{color:#625a6c;font-weight:550}.home-section-head i{font-style:normal;color:#a98acb;margin-left:5px}
.suggestions{width:100%;max-width:none;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:0 0 16px}
.suggestion{min-width:0;min-height:76px;display:grid;grid-template-columns:36px minmax(0,1fr) 14px;align-items:center;gap:11px;padding:12px 13px;border:1px solid #24202c;border-radius:13px;background:linear-gradient(145deg,rgba(22,19,29,.92),rgba(14,13,19,.9));color:#ddd5e7;}
.suggestion-icon{width:34px;height:34px;display:grid;place-items:center;border-radius:10px;background:#21192b;border:1px solid #332741}
.suggestion-icon svg{width:18px;height:18px;color:#b99bd9;stroke:currentColor;fill:none;stroke-width:1.7}
.suggestion>span:nth-child(2){display:flex;min-width:0;flex-direction:column;gap:4px}.suggestion b{font-size:12px;font-weight:620;color:#e8e1ef}.suggestion small{font-size:10px;line-height:1.35;color:#81798b;white-space:normal}.suggestion>i{font-style:normal;color:#71657f;font-size:14px;transition:transform .25s,color .25s}
.suggestion:hover{background:linear-gradient(145deg,#21192c,#15121c);border-color:#514064;transform:translateY(-3px);box-shadow:0 12px 28px rgba(0,0,0,.2)}.suggestion:hover>i{transform:translate(2px,-2px);color:#c3a4e5}
.home-content>.composer-col{max-width:none;width:100%}.home-content .composer{max-width:none}
@keyframes copyIn{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
@keyframes artReveal{from{opacity:0;transform:translateX(15px) scale(.985)}to{opacity:1;transform:none}}
@keyframes livePulse{50%{opacity:.45;box-shadow:0 0 4px rgba(173,139,219,.35)}}
@keyframes haloBreath{to{opacity:.38;transform:translate(-50%,-50%) scale(1.18)}}
@keyframes ringFloat{to{transform:translate(-50%,-50%) rotate(8deg) scale(1.05)}}
@keyframes coreHover{0%,100%{margin-top:0}50%{margin-top:-8px}}
@keyframes cardDrift{0%,100%{translate:0 0}50%{translate:0 -6px}}
@keyframes wave{to{transform:scaleY(.45);opacity:.55}}
@media(max-width:760px){
 .home-content{justify-content:flex-start!important;gap:0!important;padding:14px 15px calc(16px + var(--lift,0px))!important}
 .hero-layout{grid-template-columns:1fr;gap:12px;min-height:0;margin-bottom:20px}
 .hero-copy{padding:9px 2px 0}.hero-kicker{font-size:9px;margin-bottom:15px}
 .hero-copy h1{font-size:clamp(34px,9vw,46px);letter-spacing:-1.9px}
 .hero-description{font-size:12px;line-height:1.6;margin:12px 0 15px;max-width:360px}
 .hero-proof{gap:15px}.hero-proof span{font-size:8px}
 .hero-art{min-height:155px;height:155px;border-radius:16px}.art-core{width:66px;height:66px;border-radius:20px}.art-core-inner{inset:7px;border-radius:15px}.art-cross{font-size:29px}.ring-a{width:155px;height:62px}.ring-b{width:130px;height:105px}.art-halo{width:140px;height:140px}.art-card{padding:8px 10px;gap:5px}.art-card-top{top:12%;left:4%}.art-card-bottom{right:4%;bottom:10%}.art-card b{font-size:9px}.art-card-label,.art-card i{font-size:6px}.art-wave{height:13px}.art-index{font-size:7px;right:10px;top:10px}
 .home-section-head{font-size:8px;margin-bottom:9px}
 .suggestions{grid-template-columns:1fr;gap:7px;margin-bottom:12px}
 .suggestion{min-height:57px;padding:8px 10px;grid-template-columns:32px minmax(0,1fr) 14px;border-radius:11px}
 .suggestion-icon{width:30px;height:30px}.suggestion b{font-size:11px}.suggestion small{font-size:9px}
 .home-content .composer{min-height:56px}
}
@media(max-height:700px) and (min-width:761px){.hero-layout{min-height:225px;margin-bottom:18px}.hero-art{min-height:225px}.hero-copy h1{font-size:clamp(32px,4vw,48px)}.hero-description{margin:12px 0 17px}.suggestion{min-height:62px}}
@media(prefers-reduced-motion:reduce){.hero-copy,.hero-art,.live-dot,.art-halo,.art-ring,.art-core,.art-card,.art-wave i{animation:none!important}}


/* ---------- CHAT EXPERIENCE REFRESH ---------- */
.chat-messages{position:relative;isolation:isolate;padding:24px 20px 34px;background:radial-gradient(ellipse at 50% 0%,rgba(94,54,132,.13),transparent 48%),radial-gradient(ellipse at 12% 55%,rgba(69,43,96,.08),transparent 38%)}
.chat-messages:before{content:"";position:absolute;z-index:-1;pointer-events:none;inset:0;background-image:radial-gradient(rgba(192,158,229,.16) .7px,transparent .7px);background-size:34px 34px;opacity:.13;mask-image:linear-gradient(to bottom,black,transparent 85%)}
.message-inner{max-width:790px;gap:25px;padding:8px 0 24px;margin:0 auto;}
.conversation-head{padding:5px 2px 18px;margin-bottom:4px;border-bottom:1px solid rgba(177,143,211,.12);animation:chatHeadIn .55s both}
.conversation-kicker{display:flex;align-items:center;gap:9px;font-size:9px;letter-spacing:2.3px;font-weight:700;color:#9f8eaf}
.conversation-kicker span{width:6px;height:6px;border-radius:50%;background:#a77bdd;box-shadow:0 0 12px #a77bdd}
.conversation-title{margin-top:11px;font-size:clamp(19px,3vw,25px);font-weight:620;letter-spacing:-.7px;color:#f0eaf6;overflow-wrap:anywhere}
.conversation-sub{margin-top:5px;font-size:11px;color:#777080;letter-spacing:.15px}
.row{align-items:flex-start;gap:12px;}
.row.bot{justify-content:flex-start;padding:0 5px 0 1px}
.assistant-mark{width:32px;height:32px;flex:0 0 32px;display:grid;place-items:center;margin-top:2px;border:1px solid rgba(184,145,226,.25);border-radius:11px;background:linear-gradient(145deg,#332244,#191321);box-shadow:0 5px 18px rgba(0,0,0,.22),inset 0 1px rgba(255,255,255,.06);color:#c7a5ec;font-size:17px}
.message-body{min-width:0;max-width:calc(100% - 44px);flex:1}
.message-meta{height:20px;display:flex;align-items:center;gap:8px;margin:0 0 7px 2px;font-size:9px;letter-spacing:1.35px;color:#81758f}
.message-meta b{color:#c3a2e7;font-size:10px;letter-spacing:1.6px}
.message-meta i{width:5px;height:5px;border-radius:50%;background:#8d6bb2;opacity:.85}
.row.bot .bubble{max-width:100%;padding:15px 17px;border:1px solid rgba(173,139,209,.13);border-radius:5px 17px 17px 17px;background:linear-gradient(135deg,rgba(35,27,46,.88),rgba(22,19,29,.82));box-shadow:0 12px 32px rgba(0,0,0,.16);color:#e9e2ef;line-height:1.72;font-size:15px;backdrop-filter:blur(8px)}
.row.bot .bubble p:first-child{margin-top:0}.row.bot .bubble p:last-child{margin-bottom:0}
.row.user{justify-content:flex-end;padding:0 2px 0 45px}
.user-message{max-width:min(82%,560px);min-width:0}
.user-meta{text-align:right;margin:0 5px 7px 0;font-size:9px;letter-spacing:1.5px;color:#81758e}
.user-meta span{padding:0 4px;color:#a47bcb}
.row.user .bubble{max-width:100%;padding:13px 17px;border:1px solid rgba(179,139,226,.22);border-radius:17px 5px 17px 17px;background:linear-gradient(135deg,#49305f,#30213f 72%,#281d35);box-shadow:0 10px 28px rgba(0,0,0,.2),inset 0 1px rgba(255,255,255,.055);color:#f5effa;line-height:1.6}
.chat-composer-wrap{position:relative;flex-direction:column;align-items:center;gap:8px;padding:12px 18px max(17px,env(safe-area-inset-bottom));background:linear-gradient(to bottom,rgba(12,10,16,0),rgba(12,10,16,.88) 22%)}
.chat-composer-wrap .composer-col{width:100%;max-width:760px}
.chat-composer-wrap .composer{max-width:none}
.composer-caption{width:100%;max-width:760px;text-align:center;font-size:9px;letter-spacing:.15px;color:#655d6e}
.typing{margin-left:1px;padding:12px 15px;border:1px solid rgba(173,139,209,.12);border-radius:5px 14px 14px 14px;background:rgba(29,23,38,.75)}
@keyframes chatHeadIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@media(max-width:760px){
 .chat-messages{padding:14px 14px 25px}
 .message-inner{gap:21px;padding-top:4px}
 .conversation-head{padding:3px 2px 14px;margin-bottom:2px}
 .conversation-title{font-size:20px;margin-top:9px}
 .assistant-mark{width:29px;height:29px;flex-basis:29px;border-radius:10px;font-size:15px}
 .message-body{max-width:calc(100% - 40px)}
 .row.bot .bubble{padding:13px 14px;font-size:14px;border-radius:4px 15px 15px 15px}
 .row.user{padding-left:28px}
 .user-message{max-width:88%}
 .row.user .bubble{padding:12px 15px;font-size:14px}
 .chat-composer-wrap{padding:9px 14px max(12px,env(safe-area-inset-bottom));gap:6px}
 .composer-caption{font-size:8px}
}
@media(prefers-reduced-motion:reduce){.conversation-head{animation:none}}


/* Рабочие разделы бокового меню */
.workspace{width:100%;max-width:820px;margin:0 auto;padding:28px 22px 42px;overflow:auto;min-height:0}
.workspace-head{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;margin-bottom:24px}
.workspace-kicker{font-size:10px;letter-spacing:2px;color:#9b82b5;margin-bottom:9px}
.workspace-title{font-size:clamp(25px,5vw,34px);font-weight:650;letter-spacing:-1px;margin:0 0 8px}
.workspace-desc{font-size:14px;line-height:1.6;color:#96919e;max-width:560px;margin:0}
.workspace-mark{width:52px;height:52px;flex:0 0 52px;border-radius:16px;display:grid;place-items:center;background:linear-gradient(145deg,#30233f,#17131e);border:1px solid #393044;color:#c8a9ee;font-size:22px;box-shadow:0 12px 30px #0005}
.workspace-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.workspace-card{background:linear-gradient(145deg,#121117,#0e0d12);border:1px solid #282530;border-radius:15px;padding:17px;min-width:0}
.workspace-card h3{font-size:15px;margin:0 0 7px}.workspace-card p{font-size:13px;line-height:1.55;color:#928d9a;margin:0 0 14px}
.workspace-field{width:100%;min-height:48px;border:1px solid #302c38;border-radius:11px;background:#0b0a0f;color:#eeeaf4;padding:12px 14px;outline:none;font:inherit}
.workspace-field:focus{border-color:#7650a8;box-shadow:0 0 0 3px #7650a81c}
.workspace-area{min-height:125px;resize:vertical;line-height:1.55}
.workspace-actions{display:flex;flex-wrap:wrap;gap:9px;margin-top:12px}
.action-btn{border:1px solid #3a3047;border-radius:10px;background:#211a2a;color:#eee8f5;padding:10px 14px;font-size:13px;font-weight:570;cursor:pointer;transition:.2s}
.action-btn.primary{background:#7650a8;border-color:#7650a8;color:white}.action-btn:hover{filter:brightness(1.13);transform:translateY(-1px)}
.action-btn.danger{color:#e5a0a8;border-color:#57343c;background:#211317}
.workspace-list{display:flex;flex-direction:column;gap:9px;margin-top:14px}
.workspace-item{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:13px 14px;border:1px solid #282530;background:#100f14;border-radius:11px}
.workspace-item-main{min-width:0}.workspace-item-main b{display:block;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.workspace-item-main small{display:block;color:#85808e;font-size:11px;margin-top:5px}
.workspace-empty{border:1px dashed #302b39;border-radius:13px;padding:25px;text-align:center;color:#898491;font-size:13px;line-height:1.6}
.workspace-preview{display:block;width:100%;max-height:440px;object-fit:contain;margin-top:15px;border-radius:13px;border:1px solid #302b39;background:#09080d}
.status-pill{display:inline-flex;align-items:center;gap:7px;padding:7px 10px;border-radius:20px;background:#17141d;border:1px solid #2e2936;color:#aaa3b4;font-size:11px}
.status-pill:before{content:'';width:6px;height:6px;border-radius:50%;background:#9c80bd}
@media(max-width:600px){.workspace{padding:20px 15px 34px}.workspace-grid{grid-template-columns:1fr}.workspace-head{margin-bottom:19px}.workspace-mark{width:44px;height:44px;flex-basis:44px;border-radius:13px}}


/* Home workspace shortcuts: make the main sections visible without opening the drawer */
.home-content{justify-content:flex-start!important;overflow-y:auto;overscroll-behavior:contain;padding-top:22px!important;padding-bottom:28px!important;gap:0}
.home-content>.composer{flex:0 0 auto;margin-top:0}
@media(max-width:600px){.home-content{padding-left:15px!important;padding-right:15px!important}}


/* ---------- MOBILE LAYOUT + DRAWER FIX ---------- */
.main{min-height:0;overflow:hidden}
#view.page{height:auto;flex:1 1 0;min-height:0;overflow:hidden}
.home-content{min-height:0;flex:1 1 auto;overflow-y:auto;overscroll-behavior:contain}
.home-content>.composer-col{
 position:sticky!important;bottom:0;z-index:8;flex:0 0 auto;
 width:100%;margin-top:auto!important;padding:12px 0 max(10px,env(safe-area-inset-bottom));
 background:linear-gradient(to bottom,rgba(8,8,11,0),rgba(8,8,11,.94) 28%,#08080b 100%);
}
.chat-messages{min-height:0;flex:1 1 0}
.chat-composer-wrap{flex:0 0 auto;z-index:3}
.workspace{min-height:0}
@media(max-width:760px){
 .app{isolation:isolate}
 .sidebar{z-index:7!important}
 .overlay{z-index:6!important}
 body.drawer-open .sidebar{transform:translateX(0);visibility:visible}
 body.drawer-open .overlay{opacity:1;pointer-events:auto}
 .main{position:relative;z-index:1}
 #view.page{overflow:hidden}
 .home-content{padding-bottom:8px!important}
 .home-content>.composer-col{padding-bottom:max(12px,env(safe-area-inset-bottom))}
 .chat-composer-wrap{padding-bottom:max(12px,env(safe-area-inset-bottom))}
}


/* FIX: keep the home message composer visible without scrolling */
.home-content{padding-bottom:120px!important}
.home-content>.composer-col{
 position:fixed!important;
 left:calc(276px + max(18px, (100vw - 276px - 760px)/2));
 right:max(18px, (100vw - 276px - 760px)/2);
 bottom:max(10px, env(safe-area-inset-bottom));
 width:auto!important;max-width:760px;margin:0 auto!important;
 z-index:20!important;flex:0 0 auto!important;padding:12px 0!important;
 background:linear-gradient(to bottom,rgba(8,8,11,0),rgba(8,8,11,.94) 28%,#08080b 100%);
}
@media(max-width:760px){
 .home-content{padding-bottom:115px!important}
 .home-content>.composer-col{left:14px;right:14px;bottom:max(8px,env(safe-area-inset-bottom));max-width:none;padding:10px 0!important}
}


/* DRAWER LAYER FIX: меню всегда находится над главным экраном */
.app{
  isolation:auto!important;
  position:static!important;
  z-index:auto!important;
  animation:none!important;
  transform:none!important;
  filter:none!important;
}
@media(max-width:760px){
  .sidebar{
    position:fixed!important;
    top:0!important;left:0!important;bottom:0!important;
    height:100dvh!important;
    z-index:10002!important;
    transform:translateX(-105%);
    visibility:hidden;
    pointer-events:none;
    transition:transform .28s cubic-bezier(.2,.8,.2,1),visibility .28s;
    background:#09090c!important;
  }
  body.drawer-open .sidebar{
    transform:translateX(0)!important;
    visibility:visible!important;
    pointer-events:auto!important;
  }
  .overlay{
    position:fixed!important;inset:0!important;
    z-index:10001!important;
    display:block!important;
    background:rgba(0,0,0,.68)!important;
    opacity:0;pointer-events:none;
  }
  body.drawer-open .overlay{opacity:1!important;pointer-events:auto!important}
  .main{position:relative!important;z-index:1!important}
}


/* FINAL MOBILE CHAT LAYOUT FIX
   Keep the app viewport-sized; let the transcript scroll, not the document. */
html, body {
  position: fixed !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100% !important;
  min-height: 0 !important;
  overflow: hidden !important;
}
.app {
  position: fixed !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100dvh !important;
  min-height: 0 !important;
  display: flex !important;
  overflow: hidden !important;
  transform: none !important;
  filter: none !important;
}
.main {
  height: 100% !important;
  min-height: 0 !important;
  flex: 1 1 0 !important;
  display: flex !important;
  flex-direction: column !important;
  overflow: hidden !important;
}
.topbar { flex: 0 0 68px !important; }
#view.page {
  height: auto !important;
  min-height: 0 !important;
  flex: 1 1 0 !important;
  display: flex !important;
  flex-direction: column !important;
  overflow: hidden !important;
}
#view.page > .chat-messages {
  display: block !important;
  flex: 1 1 0 !important;
  width: 100% !important;
  min-height: 0 !important;
  overflow-x: hidden !important;
  overflow-y: auto !important;
  -webkit-overflow-scrolling: touch !important;
  overscroll-behavior-y: contain !important;
  touch-action: pan-y !important;
  justify-content: initial !important;
}
#view.page > .chat-messages > .message-inner {
  width: 100% !important;
  margin: 0 auto !important;
  padding-bottom: 26px !important;
}
#view.page > .chat-composer-wrap {
  position: relative !important;
  flex: 0 0 auto !important;
  width: 100% !important;
  z-index: 2 !important;
  padding-bottom: max(12px, env(safe-area-inset-bottom)) !important;
}
#view.page > .home-content {
  flex: 1 1 0 !important;
  min-height: 0 !important;
  overflow-y: auto !important;
  -webkit-overflow-scrolling: touch !important;
}
@media (max-width: 760px) {
  .app { height: 100dvh !important; }
  .main { width: 100% !important; }
  #view.page > .chat-messages { padding-bottom: 12px !important; }
  #view.page > .chat-composer-wrap { padding-left: 12px !important; padding-right: 12px !important; }
}


/* FINAL ANDROID VIEWPORT + COMPOSER FIX */
html, body {
  width:100% !important;
  height:100% !important;
  min-height:0 !important;
  overflow:hidden !important;
}
.app {
  position:fixed !important;
  inset:0 !important;
  height:100vh !important;
  height:100dvh !important;
  min-height:0 !important;
  overflow:hidden !important;
}
.main {
  display:flex !important;
  flex-direction:column !important;
  min-width:0 !important;
  min-height:0 !important;
  height:100% !important;
  overflow:hidden !important;
}
#view.page {
  display:flex !important;
  flex:1 1 0 !important;
  flex-direction:column !important;
  width:100% !important;
  height:auto !important;
  min-height:0 !important;
  overflow:hidden !important;
}
/* Home: keep content scrollable and composer in normal layout.
   Do not use position:fixed inside the scrolling home container. */
#view.page > .home-content {
  display:flex !important;
  flex:1 1 0 !important;
  flex-direction:column !important;
  align-items:center !important;
  justify-content:flex-start !important;
  min-height:0 !important;
  height:100% !important;
  overflow-y:auto !important;
  overflow-x:hidden !important;
  -webkit-overflow-scrolling:touch !important;
  overscroll-behavior-y:contain !important;
  padding:20px 15px 12px !important;
  gap:0 !important;
}
#view.page > .home-content > .composer-col {
  position:sticky !important;
  left:auto !important;
  right:auto !important;
  bottom:0 !important;
  z-index:12 !important;
  flex:0 0 auto !important;
  width:100% !important;
  max-width:760px !important;
  margin: auto 0 0 !important;
  padding:12px 0 max(10px, env(safe-area-inset-bottom)) !important;
  background:linear-gradient(to bottom,rgba(8,8,11,0),rgba(8,8,11,.96) 35%,#08080b 100%) !important;
}
/* Chat: transcript scrolls independently; composer remains at the bottom. */
#view.page:has(> .chat-messages) {
  display:grid !important;
  grid-template-rows:minmax(0,1fr) auto !important;
  grid-template-columns:minmax(0,1fr) !important;
}
#view.page > .chat-messages {
  display:block !important;
  width:100% !important;
  min-width:0 !important;
  min-height:0 !important;
  height:auto !important;
  overflow-x:hidden !important;
  overflow-y:auto !important;
  -webkit-overflow-scrolling:touch !important;
  overscroll-behavior:contain !important;
  touch-action:pan-y !important;
}
#view.page > .chat-messages > .message-inner {
  width:100% !important;
  max-width:760px !important;
  min-height:min-content !important;
  margin:0 auto !important;
  padding-bottom:24px !important;
}
#view.page > .chat-composer-wrap {
  position:relative !important;
  inset:auto !important;
  display:flex !important;
  flex:0 0 auto !important;
  width:100% !important;
  min-height:0 !important;
  z-index:5 !important;
  padding:10px 14px max(12px, env(safe-area-inset-bottom)) !important;
  background:linear-gradient(to bottom,rgba(8,8,11,0),rgba(8,8,11,.96) 25%,#08080b 100%) !important;
}
@media(max-width:760px) {
  .topbar { flex:0 0 68px !important; }
  #view.page > .home-content { padding-left:14px !important; padding-right:14px !important; }
  #view.page > .home-content > .composer-col { max-width:none !important; }
}



/* FINAL: stable Android chat layout. One flex column; transcript scrolls, composer stays below. */
:root { --purple-vh: 100dvh; }
html, body {
  position: relative !important; inset: auto !important;
  width: 100% !important; height: var(--purple-vh) !important;
  min-height: 0 !important; overflow: hidden !important;
  margin: 0 !important; overscroll-behavior: none !important;
}
.app {
  position: relative !important; inset: auto !important;
  width: 100% !important; height: var(--purple-vh) !important;
  min-height: 0 !important; display: flex !important;
  overflow: hidden !important;
}
.main {
  position: relative !important; height: 100% !important;
  min-height: 0 !important; min-width: 0 !important;
  flex: 1 1 auto !important; display: flex !important;
  flex-direction: column !important; overflow: hidden !important;
}
.topbar { flex: 0 0 68px !important; }
#view.page {
  position: relative !important; display: flex !important;
  flex: 1 1 0 !important; flex-direction: column !important;
  width: 100% !important; height: auto !important;
  min-height: 0 !important; overflow: hidden !important;
  animation: none !important;
}
#view.page.chat-view > .chat-messages {
  position: relative !important; display: block !important;
  flex: 1 1 0 !important; width: 100% !important;
  height: auto !important; min-height: 0 !important;
  overflow-x: hidden !important; overflow-y: auto !important;
  -webkit-overflow-scrolling: touch !important;
  overscroll-behavior-y: contain !important; touch-action: pan-y !important;
  padding: 18px 14px 24px !important;
}
#view.page.chat-view > .chat-messages > .message-inner {
  display: flex !important; flex-direction: column !important;
  width: 100% !important; max-width: 760px !important;
  min-height: min-content !important; margin: 0 auto !important;
  padding-bottom: 18px !important;
}
#view.page.chat-view > .chat-composer-wrap {
  position: relative !important; inset: auto !important;
  display: flex !important; flex: 0 0 auto !important;
  width: 100% !important; min-height: 0 !important;
  margin: 0 !important; z-index: 5 !important;
  padding: 9px 14px max(12px, env(safe-area-inset-bottom)) !important;
  background: #0b0910 !important;
}
#view.page.chat-view > .chat-composer-wrap .composer-col {
  width: 100% !important; max-width: 760px !important;
}
#view.page.chat-view > .chat-composer-wrap .composer {
  width: 100% !important; max-width: none !important;
}
#view.page:not(.chat-view) > .home-content {
  flex: 1 1 0 !important; min-height: 0 !important;
  overflow-x: hidden !important; overflow-y: auto !important;
  -webkit-overflow-scrolling: touch !important;
}
#view.page:not(.chat-view) > .home-content > .composer-col {
  position: sticky !important; left: auto !important; right: auto !important;
  bottom: 0 !important; flex: 0 0 auto !important;
  width: 100% !important; max-width: 760px !important;
  margin: auto 0 0 !important; z-index: 5 !important;
}
@media (max-width: 760px) {
  .app { width: 100% !important; }
  .main { width: 100% !important; }
  #view.page.chat-view > .chat-messages { padding: 12px 13px 18px !important; }
  #view.page.chat-view > .chat-composer-wrap { padding-left: 12px !important; padding-right: 12px !important; }
}



/* FINAL RESET: restore the original Purple chat layout on phones.
   The transcript is the only scrolling region; the composer stays at the bottom. */
html, body {
  width:100% !important;
  height:100% !important;
  min-height:0 !important;
  margin:0 !important;
  overflow:hidden !important;
}
body { min-height:100dvh !important; }
.app {
  position:relative !important;
  inset:auto !important;
  display:flex !important;
  width:100% !important;
  height:100dvh !important;
  min-height:0 !important;
  overflow:hidden !important;
}
.main {
  position:relative !important;
  display:flex !important;
  flex:1 1 auto !important;
  flex-direction:column !important;
  width:100% !important;
  height:100% !important;
  min-width:0 !important;
  min-height:0 !important;
  overflow:hidden !important;
}
.topbar { flex:0 0 68px !important; }
#view.page.chat-view {
  position:relative !important;
  display:flex !important;
  flex:1 1 0 !important;
  flex-direction:column !important;
  width:100% !important;
  height:auto !important;
  min-width:0 !important;
  min-height:0 !important;
  overflow:hidden !important;
  animation:none !important;
}
#view.page.chat-view > .chat-messages {
  position:relative !important;
  display:block !important;
  flex:1 1 0 !important;
  width:100% !important;
  height:0 !important;
  min-height:0 !important;
  max-height:none !important;
  overflow-x:hidden !important;
  overflow-y:auto !important;
  -webkit-overflow-scrolling:touch !important;
  overscroll-behavior-y:contain !important;
  touch-action:pan-y !important;
  padding:18px 18px 28px !important;
  scroll-behavior:smooth !important;
}
#view.page.chat-view > .chat-messages > .message-inner {
  display:flex !important;
  flex-direction:column !important;
  width:100% !important;
  max-width:790px !important;
  min-height:min-content !important;
  margin:0 auto !important;
  padding:6px 0 28px !important;
}
#view.page.chat-view > .chat-composer-wrap {
  position:relative !important;
  inset:auto !important;
  display:flex !important;
  flex:0 0 auto !important;
  flex-direction:column !important;
  align-items:center !important;
  width:100% !important;
  min-height:0 !important;
  margin:0 !important;
  padding:10px 18px max(12px, env(safe-area-inset-bottom)) !important;
  z-index:10 !important;
  background:linear-gradient(to bottom,rgba(12,10,16,.72),#0c0a10 28%) !important;
  border-top:1px solid rgba(177,143,211,.08) !important;
}
#view.page.chat-view > .chat-composer-wrap .composer-col {
  display:flex !important;
  flex-direction:column !important;
  width:100% !important;
  max-width:760px !important;
  min-width:0 !important;
}
#view.page.chat-view > .chat-composer-wrap .composer {
  display:flex !important;
  width:100% !important;
  max-width:none !important;
  min-height:62px !important;
  flex:0 0 auto !important;
}
#view.page.chat-view > .chat-composer-wrap textarea {
  min-width:0 !important;
  max-height:120px !important;
}
#view.page.chat-view > .chat-composer-wrap .composer-caption {
  display:block !important;
  flex:0 0 auto !important;
}
@media (max-width:760px) {
  .app { height:100dvh !important; }
  .main { width:100% !important; }
  #view.page.chat-view > .chat-messages {
    padding:13px 13px 22px !important;
  }
  #view.page.chat-view > .chat-composer-wrap {
    padding:9px 12px max(10px, env(safe-area-inset-bottom)) !important;
  }
  #view.page.chat-view > .chat-composer-wrap .composer {
    min-height:58px !important;
    border-radius:28px !important;
  }
}

</style>
</head>
<body>
<div class="app">
<aside class="sidebar">
 <div class="side-head"><div class="brand"><span class="brand-mark">✳</span> Purple</div><button class="search-btn" title="Поиск" onclick="searchChats()"><svg viewBox="0 0 24 24"><circle cx="10.8" cy="10.8" r="7.2"/><path d="m16.2 16.2 5 5"/></svg></button></div>
 <div class="nav-caption">РАБОЧЕЕ ПРОСТРАНСТВО</div>
 <div class="nav-section">
  <button class="side-link" onclick="go('Библиотека')"><span class="nav-icon"><svg viewBox="0 0 24 24"><path d="M4 4h5v16H4zM11 4h5v16h-5zM18 4h2v16h-2z"/></svg></span><span class="nav-copy"><b>Библиотека</b><small>Файлы и материалы</small></span><span class="nav-arrow">↗</span></button>
  <button class="side-link" onclick="go('Проекты')"><span class="nav-icon"><svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M3 10h18"/></svg></span><span class="nav-copy"><b>Проекты</b><small>Идеи и рабочие заметки</small></span><span class="nav-arrow">↗</span></button>
  <button class="side-link" onclick="go('Запланировано')"><span class="nav-icon"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l-3 3"/></svg></span><span class="nav-copy"><b>Запланировано</b><small>Задачи и напоминания</small></span><span class="nav-arrow">↗</span></button>
  <button class="side-link" onclick="go('Плагины')"><span class="nav-icon"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M8 8a4 4 0 0 1 6 0l2 2a4 4 0 0 1-6 6l-2-2a4 4 0 0 1 0-6z"/></svg></span><span class="nav-copy"><b>Инструменты</b><small>Возможности Purple</small></span><span class="nav-arrow">↗</span></button>
 </div>
 <div class="divider"></div>
 <div class="history-list"><div class="history-title">Недавние</div><div id="history-list"></div></div>
 <div class="side-bottom"><button class="new-chat" onclick="newChat()">▣　Чат</button><button class="settings-btn" title="Настройки" onclick="go('Настройки')"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-1.7 2.9-.2-.1a1.7 1.7 0 0 0-1.9.2 1.7 1.7 0 0 0-.8 1.5v.2H8.8v-.2a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.8.1l-.2.1-1.7-2.9.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-.9H2.8v-3.4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.1-1.8l-.1-.2 1.7-2.9.2.1a1.7 1.7 0 0 0 1.9-.2 1.7 1.7 0 0 0 .8-1.5V3h6.4v.2a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.8-.1l.2-.1 1.7 2.9-.1.2a1.7 1.7 0 0 0-.3 1.8 1.7 1.7 0 0 0 1.5 1h.2v3.4H21a1.7 1.7 0 0 0-1.6 1.1z"/></svg></button></div>
</aside>
<div class="overlay" onclick="closeDrawer()"></div>
<main class="main">
 <header class="topbar"><div class="top-left"><button class="menu-btn" onclick="toggleDrawer()"><svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h16"/></svg></button></div><button class="top-right" type="button" aria-label="Обновить" onclick="location.reload()" style="cursor:pointer;color:inherit"><svg viewBox="0 0 24 24"><path d="M7 5a8 8 0 0 1 13 5M17 19a8 8 0 0 1-13-5"/><path d="m18 4 2 6-6 1M6 20l-2-6 6-1"/></svg></div></header>
 <div id="view" class="page"><div class="boot-fallback" style="padding:28px 20px;color:#eee;max-width:760px;margin:0 auto">
  <div style="font-size:10px;letter-spacing:2px;color:#a98acb;margin:12px 0 18px">PURPLE / AI WORKSPACE</div>
  <h1 style="font-size:34px;line-height:1.12;margin:0 0 12px">Purple</h1>
  <p style="color:#aaa;line-height:1.6;margin:0 0 22px">Рабочее пространство и AI-чат.</p>
  <div style="border:1px solid #393044;background:#111016;border-radius:16px;padding:14px">
    <div style="color:#a98acb;font-size:12px;margin-bottom:8px">СООБЩЕНИЕ</div>
    <textarea id="boot-prompt" rows="2" placeholder="Напиши сообщение…" style="width:100%;background:#09090d;color:#eee;border:1px solid #302b37;border-radius:10px;padding:12px"></textarea>
    <button onclick="if(window.send){const x=document.getElementById('boot-prompt');const p=document.getElementById('prompt');if(p){p.value=x.value;window.send()}else{window.active='Чат';window.render();setTimeout(()=>{const q=document.getElementById('prompt');if(q){q.value=x.value;window.send() }},50)}}" style="margin-top:10px;background:#7650b5;color:white;border:0;border-radius:10px;padding:11px 16px">Открыть чат</button>
  </div>
</div></div>
</main>
</div>
<script>
(function(){
  function syncPurpleViewport(){
    var h=(window.visualViewport && window.visualViewport.height) || window.innerHeight || document.documentElement.clientHeight;
    document.documentElement.style.setProperty('--purple-vh', Math.max(240, Math.round(h))+'px');
  }
  syncPurpleViewport();
  window.addEventListener('resize', syncPurpleViewport, {passive:true});
  window.addEventListener('orientationchange', function(){setTimeout(syncPurpleViewport,180);}, {passive:true});
  if(window.visualViewport){window.visualViewport.addEventListener('resize',syncPurpleViewport,{passive:true});}
})();
window.addEventListener('error', function(ev){
  try {
    const v=document.getElementById('view');
    if(v) v.innerHTML='<div style="margin:28px 18px;padding:18px;border:1px solid #704b80;border-radius:14px;background:#17111f;color:#f4eff8"><b style="color:#d4b3ff">Purple: ошибка интерфейса</b><p style="color:#c8bdcf;font-size:13px;line-height:1.5">Не удалось загрузить экран. Обнови страницу. Техническая причина: '+String(ev.message||'неизвестная ошибка').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))+'</p><button onclick="location.reload()" style="background:#7650b5;color:white;border:0;padding:10px 14px;border-radius:9px">Перезагрузить</button></div>';
  } catch(e) {}
});
const LS_HIST='hist',LS_SET='settings',LS_PROJECTS='purple_projects_v1',LS_LIBRARY='purple_library_v1',LS_PLANNED='purple_planned_v1';
let messages=[],chats=[],curIdx=-1,active='Главная',typing=false,filterQ='',reqId=0,ctrl=null,renderedCount=0,stick=false,listening=false,rec=null,toastT=null;
let settings={speak:false};
let projects=[],libraryItems=[],plannedItems=[],libraryMode=false,activeProject=null,imageBusy=false,imageResult='';
try{projects=JSON.parse(localStorage.getItem(LS_PROJECTS)||'[]')||[]}catch(e){projects=[]}
try{libraryItems=JSON.parse(localStorage.getItem(LS_LIBRARY)||'[]')||[]}catch(e){libraryItems=[]}
try{plannedItems=JSON.parse(localStorage.getItem(LS_PLANNED)||'[]')||[]}catch(e){plannedItems=[]}
let pending=[],busy=0;
const MAX_SLOTS=5;
const imgs={};
try{const h=JSON.parse(localStorage.getItem(LS_HIST)||'[]');if(Array.isArray(h))chats=h.filter(c=>c&&Array.isArray(c.messages))}catch(e){}
try{Object.assign(settings,JSON.parse(localStorage.getItem(LS_SET)||'{}'))}catch(e){}
if(typeof settings.lift!=='number')settings.lift=/YaBrowser/i.test(navigator.userAgent)?90:0;
function applyLift(){document.documentElement.style.setProperty('--lift',settings.lift+'px');}
function setLift(v){settings.lift=v;saveSettings();applyLift();render();}
applyLift();
function persist(){try{localStorage.setItem(LS_HIST,JSON.stringify(chats))}catch(e){}}
function saveSettings(){try{localStorage.setItem(LS_SET,JSON.stringify(settings))}catch(e){}}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function mdTables(t){
 const lines=t.split('\n'),out=[];const isRow=l=>/^\s*\|.*\|\s*$/.test(l);
 const isSep=r=>r.every(c=>/^:?-{2,}:?$/.test(c));
 let i=0;
 while(i<lines.length){
  if(isRow(lines[i])){
   let k=i;while(k<lines.length&&isRow(lines[k]))k++;
   const rows=lines.slice(i,k).map(l=>l.trim().replace(/^\||\|$/g,'').split('|').map(c=>c.trim()));
   const head=rows.length>1&&isSep(rows[1]);
   let h='<div class="tbl"><table>';
   rows.forEach((r,n)=>{if(isSep(r))return;const tg=head&&n===0?'th':'td';h+='<tr>'+r.map(c=>'<'+tg+'>'+c+'</'+tg+'>').join('')+'</tr>';});
   out.push(h+'</table></div>');i=k;
  }else{out.push(lines[i]);i++;}
 }
 return out.join('\n');
}
function md(s){
 let t=esc(s);const blocks=[];
 t=t.replace(/```(?:\w+)?\n?([\s\S]*?)```/g,(_,c)=>{blocks.push(c.replace(/\n$/,''));return '\u0000'+(blocks.length-1)+'\u0000';});
 t=mdTables(t);
 t=t.replace(/&lt;br\s*\/?&gt;/gi,'<br>');
 t=t.replace(/`([^`\n]+)`/g,'<code>$1</code>');
 t=t.replace(/^#{1,4}\s+(.+)$/gm,'<b>$1</b>');
 t=t.replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>');
 t=t.replace(/(^|[^*\w])\*([^*\s][^*\n]*?)\*(?![*\w])/g,'$1<i>$2</i>');
 t=t.replace(/\u0000(\d+)\u0000/g,(_,i)=>'<pre><code>'+blocks[i]+'</code></pre>');
 return t;
}
function toast(s){let t=document.getElementById('toast');if(!t){t=document.createElement('div');t.id='toast';t.className='toast';document.body.appendChild(t);}t.textContent=s;t.classList.add('show');clearTimeout(toastT);toastT=setTimeout(()=>t.classList.remove('show'),2300);}
function toggleDrawer(){document.body.classList.toggle('drawer-open')}
function closeDrawer(){document.body.classList.remove('drawer-open')}
function showNotice(s){closeDrawer();toast(s);}
function saveLocal(key,value){try{localStorage.setItem(key,JSON.stringify(value));return true}catch(e){toast('Недостаточно места в памяти браузера');return false}}
function sectionHead(kicker,title,desc,mark){return `<div class="workspace-head"><div><div class="workspace-kicker">${kicker}</div><h1 class="workspace-title">${title}</h1><p class="workspace-desc">${desc}</p></div><div class="workspace-mark">${mark}</div></div>`}
function safeDate(ts){try{return new Date(ts).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'})}catch(e){return ''}}
function openLibraryPicker(){libraryMode=true;pickFiles()}
async function saveLibraryFiles(files){for(const f of files){try{const a=await readAttachment(f);const entry={id:Date.now()+Math.random(),name:a.name||f.name,kind:a.kind,added:Date.now()};if(a.kind==='text')entry.text=a.text;else if(a.kind==='image'&&a.data.length<1400000)entry.data=a.data;else if(a.kind==='image')throw new Error('изображение слишком большое для локальной библиотеки');else throw new Error('видео пока можно прикреплять прямо к чату');libraryItems.unshift(entry);if(!saveLocal(LS_LIBRARY,libraryItems))return;}catch(e){toast((f.name||'Файл')+': '+(e.message||'ошибка'));}}render();}
function removeLibraryItem(id){libraryItems=libraryItems.filter(x=>x.id!==id);saveLocal(LS_LIBRARY,libraryItems);render()}
function sendLibraryItem(id){const a=libraryItems.find(x=>x.id===id);if(!a)return;pending.push(a.kind==='image'?{kind:'image',name:a.name,data:a.data,thumb:a.data}:{kind:'text',name:a.name,text:a.text});active='Чат';closeDrawer();render();toast('Файл добавлен к сообщению');}
function createProject(){const title=prompt('Название проекта:');if(!title||!title.trim())return;const item={id:Date.now(),title:title.trim().slice(0,70),body:'',updated:Date.now()};projects.unshift(item);saveLocal(LS_PROJECTS,projects);activeProject=item.id;render();}
function openProject(id){activeProject=id;active='Проект';closeDrawer();render()}
function saveProject(){const p=projects.find(x=>x.id===activeProject);if(!p)return;const el=document.getElementById('project-body'),ti=document.getElementById('project-title');p.body=el?el.value:p.body;p.title=ti?ti.value.trim().slice(0,70)||p.title:p.title;p.updated=Date.now();saveLocal(LS_PROJECTS,projects);toast('Проект сохранён');}
function deleteProject(id){if(!confirm('Удалить проект?'))return;projects=projects.filter(x=>x.id!==id);saveLocal(LS_PROJECTS,projects);if(activeProject===id){activeProject=null;active='Проекты'}render();}
function createPlanned(){const title=prompt('Что нужно напомнить?');if(!title||!title.trim())return;const when=prompt('Дата и время (например: 2026-12-14 18:30):');if(!when)return;const d=new Date(when.replace(' ','T'));if(!Number.isFinite(d.getTime())||d.getTime()<=Date.now()){toast('Укажи корректное время в будущем');return;}plannedItems.push({id:Date.now(),title:title.trim().slice(0,120),at:d.getTime(),done:false});plannedItems.sort((a,b)=>a.at-b.at);saveLocal(LS_PLANNED,plannedItems);if('Notification'in window&&Notification.permission==='default')Notification.requestPermission();render();toast('Напоминание добавлено. Страница должна оставаться открытой.');}
function deletePlanned(id){plannedItems=plannedItems.filter(x=>x.id!==id);saveLocal(LS_PLANNED,plannedItems);render()}
function checkPlanned(){const now=Date.now();let changed=false;plannedItems.forEach(x=>{if(!x.done&&x.at<=now){x.done=true;changed=true;toast('Напоминание: '+x.title);if('Notification'in window&&Notification.permission==='granted')new Notification('Purple — напоминание',{body:x.title});}});if(changed){saveLocal(LS_PLANNED,plannedItems);if(active==='Запланировано')render();}}
setInterval(checkPlanned,15000);
async function generateImage(){const input=document.getElementById('image-prompt');if(!input||imageBusy)return;const promptText=input.value.trim();if(!promptText){toast('Опиши изображение');return;}imageBusy=true;imageResult='';render();const box=document.getElementById('image-result');if(box)box.innerHTML='<div class="workspace-empty">Создаю изображение…<br>Это может занять немного времени.</div>';try{const url='/api/image?'+new URLSearchParams({p:promptText,s:String(Math.floor(Math.random()*4294967295))});const r=await fetch(url);if(!r.ok)throw new Error((await r.text()).slice(0,220)||'Не удалось создать изображение');const blob=await r.blob();imageResult=URL.createObjectURL(blob);if(active==='Изображения')render();}catch(e){const b=document.getElementById('image-result');if(b)b.innerHTML=`<div class="workspace-empty">${esc(e.message||'Ошибка генерации')}</div>`;}finally{imageBusy=false;const btn=document.getElementById('image-generate');if(btn)btn.disabled=false;}}
function autosize(i){i.style.height='auto';i.style.height=Math.min(i.scrollHeight,130)+'px';}

/* ---------- история чатов ---------- */
function saveCurrent(){
 if(!messages.length)return;
 const snap=messages.map(m=>{const c={...m};delete c.thumbs;return c;});
 if(curIdx>=0&&chats[curIdx]){chats[curIdx].messages=snap;}
 else{
  const first=messages.find(m=>m.role==='user')||messages[0];
  chats.push({title:String(first.text||'Чат').slice(0,38),messages:snap});
  if(chats.length>50)chats.shift();
  curIdx=chats.length-1;
 }
 persist();updateHistory();
}
function updateHistory(){
 const q=filterQ.toLowerCase();
 const items=chats.map((h,i)=>({h,i})).filter(o=>!q||String(o.h.title).toLowerCase().includes(q)||o.h.messages.some(m=>String(m.text||'').toLowerCase().includes(q))).reverse();
 document.getElementById('history-list').innerHTML=items.map(o=>`<div class="history-item${o.i===curIdx?' current':''}" onclick="openHistory(${o.i})"><span>${esc(o.h.title)}</span><button class="del" title="Удалить" onclick="event.stopPropagation();deleteChat(${o.i})">×</button></div>`).join('')||'<div class="history-item muted">Ничего нет</div>';
}
function searchChats(){const q=prompt('Поиск по чатам (пусто — сбросить):',filterQ);if(q===null)return;filterQ=q.trim();updateHistory();}
function resetState(){reqId++;if(ctrl){ctrl.abort();ctrl=null;}typing=false;stopSpeak();}
function newChat(){saveCurrent();resetState();messages=[];curIdx=-1;renderedCount=0;active='Главная';closeDrawer();render();updateHistory();}
function openHistory(i){
 const h=chats[i];if(!h)return;
 saveCurrent();resetState();
 const j=chats.indexOf(h);if(j<0)return;
 messages=h.messages.map(m=>({...m}));curIdx=j;renderedCount=messages.length;stick=true;active='Чат';
 closeDrawer();render();updateHistory();
}
function deleteChat(i){
 if(!chats[i])return;
 chats.splice(i,1);
 if(curIdx===i){resetState();messages=[];curIdx=-1;renderedCount=0;active='Главная';render();}
 else if(curIdx>i){curIdx--;}
 persist();updateHistory();
}
function clearHistory(){if(!confirm('Удалить всю историю чатов?'))return;chats=[];curIdx=-1;persist();updateHistory();toast('История очищена');}
function go(name){active=name;closeDrawer();render();}

/* ---------- отрисовка ---------- */
function render(){
 const view=document.getElementById('view');
 view.classList.toggle('chat-view', active==='Чат');
 const old=document.getElementById('prompt');const draft=old?old.value:'';
 const oldSc=document.getElementById('chat-messages');
 const keep=oldSc?{top:oldSc.scrollTop,bottom:oldSc.scrollHeight-oldSc.scrollTop-oldSc.clientHeight<80}:{top:0,bottom:true};
 if(active==='Главная'){
  view.innerHTML=`<div class="home-content"><section class="hero-layout"><div class="hero-copy"><div class="hero-kicker"><span class="live-dot"></span> PURPLE <i>/</i> AI WORKSPACE</div><h1>Меньше рутины.<br>Больше <em>возможностей.</em></h1><p class="hero-description">Тексты, идеи, расчёты и ответы — собраны в одном пространстве. Просто начни с вопроса.</p><div class="hero-proof"><span><b>01</b> ДУМАТЬ</span><span><b>02</b> СОЗДАВАТЬ</span><span><b>03</b> РЕШАТЬ</span></div></div><div class="hero-art" aria-hidden="true"><div class="art-grid"></div><div class="art-halo"></div><div class="art-ring ring-a"></div><div class="art-ring ring-b"></div><div class="art-core"><span class="art-core-inner"></span><span class="art-cross">✳</span></div><div class="art-card art-card-top"><span class="art-card-label">PURPLE ENGINE</span><b>Идеи → результат</b><i>● SYSTEM ONLINE</i></div><div class="art-card art-card-bottom"><span class="art-wave"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></span><b>THINK · CREATE · SOLVE</b></div><span class="art-index">P / 01</span></div></section><div class="home-section-head"><span>С ЧЕГО НАЧНЁМ</span><span>БЫСТРЫЙ ДОСТУП <i>↘</i></span></div><div class="suggestions"><div class="suggestion" onclick="quick('погода в Москве')"><span class="suggestion-icon"><svg viewBox="0 0 24 24"><path d="M3 9a9 9 0 0 1 18 0c0 4-3 5-4 7H7c-1-2-4-3-4-7zM8 20h8M9 17h6"/></svg></span><span><b>Узнать</b><small>Погода и полезная информация</small></span><i>↗</i></div><div class="suggestion" onclick="quick('(125+75)*3/4')"><span class="suggestion-icon"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 20"/></svg></span><span><b>Рассчитать</b><small>Примеры, проценты и формулы</small></span><i>↗</i></div><div class="suggestion" onclick="quick('Помоги написать или отредактировать текст')"><span class="suggestion-icon"><svg viewBox="0 0 24 24"><path d="m4 16-1 5 5-1L20 8l-4-4zM14 6l4 4"/></svg></span><span><b>Создать</b><small>Текст, идеи и новые проекты</small></span><i>↗</i></div></div>${composerHTML()}</div>`;
 }else if(active==='Чат'){
  const rows=messages.map((m,i)=>{
   const bot=m.role==='bot';
   const ico=k=>k==='image'?'🖼':k==='video'?'🎞':'📄';
   const att=(m.files&&m.files.length)?`<div class="atts">${(m.thumbs||[]).map(t=>`<img class="att-th" src="${t}">`).join('')}${m.files.map(f=>`<span class="att-chip">${ico(f.k)} ${esc(f.n)}</span>`).join('')}</div>`:'';
   return bot
    ? `<div class="row bot${i>=renderedCount?' fresh':''}"><div class="assistant-mark" aria-hidden="true"><span>✳</span></div><div class="message-body"><div class="message-meta"><b>PURPLE</b><span>AI ASSISTANT</span><i></i></div><div class="bubble">${att}${md(m.text||'')}${m.img?imgHTML(m.img):''}</div></div></div>`
    : `<div class="row user${i>=renderedCount?' fresh':''}"><div class="user-message"><div class="user-meta">ВЫ <span>·</span> СООБЩЕНИЕ</div><div class="bubble">${att}${esc(m.text||'')}${m.img?imgHTML(m.img):''}</div></div></div>`;
  }).join('');
  const dots=typing?'<div class="row bot"><div class="typing">Печатает… <i class="dot"></i><i class="dot"></i><i class="dot"></i></div></div>':'';
  const chatTitle=messages.find(m=>m.role==='user')?.text||'Новый диалог';
  view.innerHTML=`<div class="chat-messages" id="chat-messages"><div class="message-inner"><div class="conversation-head"><div class="conversation-kicker"><span></span> PURPLE / PRIVATE SPACE</div><div class="conversation-title">${esc(String(chatTitle).slice(0,54))}</div><div class="conversation-sub">Ваш диалог · ответы появляются здесь</div></div>${rows}${dots}</div></div><div class="chat-composer-wrap">${composerHTML()}<div class="composer-caption">PURPLE может ошибаться. Проверяйте важную информацию.</div></div>`;
  const sc=document.getElementById('chat-messages');sc.style.scrollBehavior='auto';
  sc.scrollTop=(keep.bottom||stick)?sc.scrollHeight:keep.top;
 }else if(active==='Библиотека'){
  const entries=libraryItems.map(x=>`<div class="workspace-item"><div class="workspace-item-main"><b>${esc(x.name)}</b><small>${x.kind==='image'?'Изображение':'Текстовый документ'} · добавлен ${safeDate(x.added)}</small></div><div class="workspace-actions"><button class="action-btn" onclick="sendLibraryItem(${x.id})">В чат</button><button class="action-btn danger" onclick="removeLibraryItem(${x.id})">Удалить</button></div></div>`).join('');
  view.innerHTML=`<div class="workspace">${sectionHead('PURPLE / FILES','Библиотека','Локальное хранилище документов и изображений. Файлы остаются в памяти этого браузера на устройстве.','▤')}<div class="workspace-card"><h3>Ваши материалы</h3><p>Добавь текстовый файл, PDF, DOCX или изображение. Документ можно отправить прямо в чат для анализа.</p><button class="action-btn primary" onclick="openLibraryPicker()">＋ Добавить файлы</button></div><div class="workspace-list">${entries||'<div class="workspace-empty">Библиотека пока пуста.<br>Добавленные материалы появятся здесь.</div>'}</div></div>`;
 }else if(active==='Проекты'){
  const entries=projects.map(x=>`<div class="workspace-item"><div class="workspace-item-main"><b>${esc(x.title)}</b><small>Изменён ${safeDate(x.updated)}</small></div><div class="workspace-actions"><button class="action-btn" onclick="openProject(${x.id})">Открыть</button><button class="action-btn danger" onclick="deleteProject(${x.id})">Удалить</button></div></div>`).join('');
  view.innerHTML=`<div class="workspace">${sectionHead('PURPLE / WORKSPACE','Проекты','Сохраняй черновики, идеи и рабочие заметки отдельно от истории переписки.','▱')}<div class="workspace-card"><h3>Новое пространство</h3><p>Создай проект и веди в нём заметки. Изменения сохраняются локально.</p><button class="action-btn primary" onclick="createProject()">＋ Создать проект</button></div><div class="workspace-list">${entries||'<div class="workspace-empty">Пока нет проектов.<br>Создай первый — он появится в этом списке.</div>'}</div></div>`;
 }else if(active==='Проект'){
  const pr=projects.find(x=>x.id===activeProject);if(!pr){active='Проекты';render();return;}
  view.innerHTML=`<div class="workspace">${sectionHead('PURPLE / PROJECT','Рабочая область','Твои заметки и материалы проекта сохраняются на этом устройстве.','▱')}<div class="workspace-card"><input id="project-title" class="workspace-field" value="${esc(pr.title)}" maxlength="70"><textarea id="project-body" class="workspace-field workspace-area" style="margin-top:12px;min-height:48vh" placeholder="Запиши идею, план или заметки…">${esc(pr.body||'')}</textarea><div class="workspace-actions"><button class="action-btn primary" onclick="saveProject()">Сохранить</button><button class="action-btn" onclick="active='Проекты';render()">К проектам</button></div></div></div>`;
 }else if(active==='Запланировано'){
  const entries=plannedItems.map(x=>`<div class="workspace-item"><div class="workspace-item-main"><b>${esc(x.title)}</b><small>${safeDate(x.at)} · ${x.done?'Уведомление показано':'Ожидает'}</small></div><button class="action-btn danger" onclick="deletePlanned(${x.id})">Удалить</button></div>`).join('');
  view.innerHTML=`<div class="workspace">${sectionHead('PURPLE / PLANNER','Запланировано','Создавай напоминания. Пока страница открыта, Purple проверяет время и показывает уведомления.','◷')}<div class="workspace-card"><h3>Новое напоминание</h3><p>Укажи задачу и дату со временем, например 2026-12-14 18:30.</p><button class="action-btn primary" onclick="createPlanned()">＋ Добавить напоминание</button></div><div class="workspace-list">${entries||'<div class="workspace-empty">Нет запланированных задач.</div>'}</div></div>`;
 }else if(active==='Плагины'){
  view.innerHTML=`<div class="workspace">${sectionHead('PURPLE / EXTENSIONS','Инструменты','Встроенные возможности приложения. Внешние плагины и сторонние аккаунты пока не подключены.','⟡')}<div class="workspace-grid"><div class="workspace-card"><h3>Работа с файлами</h3><p>Прикрепляй изображения, PDF, DOCX и текстовые документы к сообщению.</p><span class="status-pill">Доступно</span></div><div class="workspace-card"><h3>Работа с контекстом</h3><p>Purple может анализировать прикреплённые изображения и документы прямо в переписке.</p><span class="status-pill">В чате</span></div><div class="workspace-card"><h3>Голосовой ввод</h3><p>Распознавание речи средствами браузера, если он поддерживает эту функцию.</p><span class="status-pill">Зависит от браузера</span></div><div class="workspace-card"><h3>Озвучивание ответов</h3><p>Чтение ответов вслух с помощью синтеза речи браузера.</p><div class="workspace-actions"><button class="action-btn" onclick="settings.speak=!settings.speak;saveSettings();render();toast(settings.speak?'Озвучивание включено':'Озвучивание выключено')">${settings.speak?'Выключить':'Включить'}</button></div></div></div><div class="workspace-empty" style="margin-top:14px">Подключение внешних плагинов пока не реализовано в этой сборке Purple.</div></div>`;
 }else if(active==='Настройки'){
  view.innerHTML=`<div class="panel"><div class="title">Настройки</div><div class="subtitle">Настройки приложения</div><div class="card switchrow"><span>Озвучивать ответы</span><div class="toggle${settings.speak?' on':''}" onclick="toggleSpeak(this)"></div></div><div class="card"><div>Поднять поле ввода</div><div class="hint">Если его закрывает панель браузера (адрес, «Перевести»)</div><div class="seg">${[0,50,90,130].map(v=>`<button class="seg-b${settings.lift===v?' on':''}" onclick="setLift(${v})">${v===0?'Нет':v}</button>`).join('')}</div></div><div class="card switchrow"><span>История чатов</span><button class="open" onclick="clearHistory()">Очистить</button></div></div>`;
 }
 stick=false;renderedCount=messages.length;
 bindComposer();
 const inp=document.getElementById('prompt');if(inp&&draft){inp.value=draft;autosize(inp);}
 if(listening)setMic(true);
}
function trayHTML(){
 if(!pending.length&&!busy)return '';
 const chips=pending.map((a,i)=>`<div class="chip">${a.thumb?`<img src="${a.thumb}">`:`<span class="chip-ic">📄</span>`}<span class="chip-n">${esc(a.name)}</span><button class="chip-x" title="Убрать" onclick="removeAtt(${i})">×</button></div>`).join('');
 return `<div class="tray">${chips}${busy?'<div class="chip">⏳ Обрабатываю…</div>':''}</div>`;
}
function composerHTML(){return `<div class="composer-col">${trayHTML()}<div class="composer"><button class="circle-icon" title="Прикрепить файл" onclick="pickFiles()">＋</button><textarea id="prompt" rows="1" placeholder="Спросить ChatGPT"></textarea><button class="mic" title="Голосовой ввод" onclick="toggleMic()"><svg viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5m-4 0h8"/></svg></button><button class="voice" title="Отправить" onclick="send()"><svg viewBox="0 0 24 24"><path d="M12 19V5M5 12l7-7 7 7" stroke-linejoin="round"/></svg></button></div></div>`;}
function bindComposer(){
 const input=document.getElementById('prompt');if(!input)return;
 const fine=window.matchMedia&&window.matchMedia('(pointer:fine)').matches;
 input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&fine){e.preventDefault();send();}});
 input.addEventListener('input',()=>autosize(input));
 if(fine)input.focus();
}

/* ---------- картинки ---------- */
function imgHTML(u){
 let st=imgs[u];
 if(!st){st=imgs[u]={s:'load'};loadImg(u);}
 if(st.s==='ok')return `<img class="gen-img" src="${st.src}" onclick="window.open(this.src)">`;
 if(st.s==='err')return `<div class="img-err">Не удалось создать картинку: ${esc(st.msg)} <button class="open" data-u="${esc(u)}" onclick="retryImg(this.dataset.u)">Повторить</button></div>`;
 return '<div class="gen-img loading">Создаю картинку…</div>';
}
function loadImg(u){
 fetch(u).then(r=>{if(!r.ok)return r.text().then(t=>{throw new Error(t.slice(0,300)||('HTTP '+r.status));});return r.blob();})
 .then(b=>{imgs[u]={s:'ok',src:URL.createObjectURL(b)};})
 .catch(e=>{imgs[u]={s:'err',msg:(e&&e.message)||'ошибка'};})
 .finally(()=>{if(active==='Чат')render();});
}
function retryImg(u){imgs[u]={s:'load'};loadImg(u);render();}

/* ---------- голос ---------- */
function speak(t){
 if(!settings.speak||!t||!('speechSynthesis' in window))return;
 try{speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(String(t).slice(0,600));u.lang='ru-RU';speechSynthesis.speak(u);}catch(e){}
}
function stopSpeak(){try{if('speechSynthesis' in window)speechSynthesis.cancel();}catch(e){}}
function toggleSpeak(el){settings.speak=!settings.speak;el.classList.toggle('on',settings.speak);saveSettings();if(!settings.speak)stopSpeak();}
function setMic(on){document.querySelectorAll('.mic').forEach(b=>b.classList.toggle('rec',on));}
function toggleMic(){
 const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!SR){toast('Голосовой ввод не поддерживается в этом браузере');return;}
 if(listening&&rec){rec.stop();return;}
 rec=new SR();rec.lang='ru-RU';rec.interimResults=false;rec.maxAlternatives=1;
 rec.onstart=()=>{listening=true;setMic(true);};
 rec.onend=()=>{listening=false;setMic(false);};
 rec.onerror=e=>{toast('Микрофон: '+((e&&e.error)||'ошибка'));};
 rec.onresult=e=>{const t=e.results[0][0].transcript;const i=document.getElementById('prompt');if(i){i.value=(i.value?i.value+' ':'')+t;autosize(i);i.focus();}};
 try{rec.start();}catch(e){}
}

/* ---------- вложения ---------- */
const fp=document.createElement('input');fp.type='file';fp.multiple=true;fp.style.display='none';
fp.addEventListener('change',onPick);document.body.appendChild(fp);
function pickFiles(){fp.value='';fp.click();}
function removeAtt(i){pending.splice(i,1);render();}
function slots(){return pending.reduce((n,a)=>n+(a.kind==='image'?1:a.kind==='video'?a.frames.length:0),0);}
async function onPick(){
 const files=Array.from(fp.files||[]);fp.value='';
 if(libraryMode){libraryMode=false;await saveLibraryFiles(files);return;}
 for(const f of files){
  if(pending.length>=6){toast('Можно прикрепить не больше 6 файлов');break;}
  busy++;render();
  try{pending.push(await readAttachment(f));}
  catch(e){toast((f.name||'Файл')+': '+((e&&e.message)||'не удалось прочитать'));}
  finally{busy--;render();}
 }
}
const TEXT_EXT=/\.(txt|md|csv|tsv|json|log|py|js|ts|jsx|tsx|html|htm|css|xml|yaml|yml|ini|toml|sql|sh|c|cpp|h|java|kt|go|rs|rb|php|cfg|conf|srt|vtt)$/i;
async function readAttachment(f){
 const t=f.type||'',n=f.name||'file';
 if(t.startsWith('image/'))return readImage(f);
 if(t.startsWith('video/'))return readVideo(f);
 if(t==='application/pdf'||/\.pdf$/i.test(n))return readPdf(f);
 if(/\.docx$/i.test(n))return readDocx(f);
 if(t.startsWith('text/')||t==='application/json'||t==='application/xml'||TEXT_EXT.test(n))return readText(f);
 throw new Error('этот тип файла пока не поддерживается');
}
async function loadBitmap(file){
 if(window.createImageBitmap){try{return await createImageBitmap(file,{imageOrientation:'from-image'});}catch(e){}}
 return await new Promise((res,rej)=>{const u=URL.createObjectURL(file);const im=new Image();im.onload=()=>{URL.revokeObjectURL(u);res(im);};im.onerror=()=>rej(new Error('не удалось открыть изображение'));im.src=u;});
}
function drawScaled(src,w,h,max,q){
 const k=Math.min(1,max/Math.max(w,h));const cw=Math.max(1,Math.round(w*k)),ch=Math.max(1,Math.round(h*k));
 const c=document.createElement('canvas');c.width=cw;c.height=ch;const x=c.getContext('2d');
 x.fillStyle='#fff';x.fillRect(0,0,cw,ch);x.drawImage(src,0,0,cw,ch);
 return c.toDataURL('image/jpeg',q);
}
async function readImage(f){
 if(f.size>40e6)throw new Error('изображение больше 40 МБ');
 if(slots()>=MAX_SLOTS)throw new Error('можно не больше '+MAX_SLOTS+' картинок за раз');
 const b=await loadBitmap(f);const w=b.width||b.naturalWidth,h=b.height||b.naturalHeight;
 const out={kind:'image',name:f.name||'image',data:drawScaled(b,w,h,1280,0.8),thumb:drawScaled(b,w,h,96,0.6)};
 if(b.close)b.close();
 return out;
}
function seek(v,t){return new Promise((res,rej)=>{
 if(Math.abs(v.currentTime-t)<0.01){res();return;}
 const to=setTimeout(()=>rej(new Error('не удалось перемотать видео')),10000);
 v.onseeked=()=>{clearTimeout(to);res();};
 try{v.currentTime=t;}catch(e){clearTimeout(to);rej(e);}
});}
async function readVideo(f){
 if(f.size>400e6)throw new Error('видео больше 400 МБ');
 const free=MAX_SLOTS-slots();if(free<=0)throw new Error('нет места: максимум '+MAX_SLOTS+' картинок/кадров за раз');
 const url=URL.createObjectURL(f);
 const v=document.createElement('video');v.muted=true;v.playsInline=true;v.preload='auto';
 try{
  v.src=url;
  await new Promise((res,rej)=>{const to=setTimeout(()=>rej(new Error('видео не загрузилось')),25000);v.onloadeddata=()=>{clearTimeout(to);res();};v.onerror=()=>{clearTimeout(to);rej(new Error('браузер не смог открыть это видео'));};});
  const dur=isFinite(v.duration)?v.duration:0;const n=Math.min(4,free);
  const frames=[];let thumb='';
  for(let i=0;i<n;i++){
   const t=dur?Math.max(0,Math.min(dur-0.1,(i+0.5)/n*dur)):0;
   await seek(v,t);
   if(!v.videoWidth)throw new Error('не удалось прочитать кадры видео');
   frames.push(drawScaled(v,v.videoWidth,v.videoHeight,768,0.7));
   if(!thumb)thumb=drawScaled(v,v.videoWidth,v.videoHeight,96,0.6);
  }
  return {kind:'video',name:f.name||'video',frames,dur:Math.round(dur),thumb};
 }finally{URL.revokeObjectURL(url);v.removeAttribute('src');try{v.load();}catch(e){}}
}
async function readText(f){
 if(f.size>2e6)throw new Error('файл больше 2 МБ');
 const t=await f.text();
 if(t.slice(0,2000).indexOf('\u0000')>=0)throw new Error('это не текстовый файл');
 return {kind:'text',name:f.name||'file',text:t.slice(0,60000)+(t.length>60000?'\n…(обрезано)':'')};
}
let pdfLib=null;
async function loadPdfJs(){
 if(pdfLib)return pdfLib;
 const base='https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/';
 await new Promise((res,rej)=>{const s=document.createElement('script');s.src=base+'pdf.min.js';s.onload=res;s.onerror=()=>rej(new Error('не удалось загрузить модуль чтения PDF'));document.head.appendChild(s);});
 const code=await (await fetch(base+'pdf.worker.min.js')).text();
 window.pdfjsLib.GlobalWorkerOptions.workerSrc=URL.createObjectURL(new Blob([code],{type:'text/javascript'}));
 pdfLib=window.pdfjsLib;return pdfLib;
}
async function readPdf(f){
 if(f.size>25e6)throw new Error('PDF больше 25 МБ');
 const lib=await loadPdfJs();
 const doc=await lib.getDocument({data:new Uint8Array(await f.arrayBuffer()),isEvalSupported:false}).promise;
 const pages=Math.min(doc.numPages,40);let out='';
 for(let i=1;i<=pages&&out.length<60000;i++){const p=await doc.getPage(i);const tc=await p.getTextContent();out+='\n[стр. '+i+']\n'+tc.items.map(it=>it.str).join(' ');}
 out=out.trim();
 if(out.replace(/\[стр\. \d+\]|\s/g,'').length<20)throw new Error('в PDF нет текста (похоже на скан)');
 return {kind:'text',name:f.name||'document.pdf',text:out.slice(0,60000)+(doc.numPages>pages?'\n…(показаны первые '+pages+' стр.)':'')};
}
async function readDocx(f){
 if(f.size>15e6)throw new Error('файл больше 15 МБ');
 const buf=new Uint8Array(await f.arrayBuffer());const dv=new DataView(buf.buffer,buf.byteOffset,buf.byteLength);
 let eocd=-1;for(let i=buf.length-22;i>=Math.max(0,buf.length-65557);i--){if(dv.getUint32(i,true)===0x06054b50){eocd=i;break;}}
 if(eocd<0)throw new Error('это не файл docx');
 const cnt=dv.getUint16(eocd+10,true);let p=dv.getUint32(eocd+16,true);let entry=null;
 for(let k=0;k<cnt;k++){
  if(dv.getUint32(p,true)!==0x02014b50)break;
  const method=dv.getUint16(p+10,true),csize=dv.getUint32(p+20,true),nlen=dv.getUint16(p+28,true),elen=dv.getUint16(p+30,true),clen=dv.getUint16(p+32,true),off=dv.getUint32(p+42,true);
  const name=new TextDecoder().decode(buf.subarray(p+46,p+46+nlen));
  if(name==='word/document.xml'){entry={method,csize,off};break;}
  p+=46+nlen+elen+clen;
 }
 if(!entry)throw new Error('в файле нет текста документа');
 const start=entry.off+30+dv.getUint16(entry.off+26,true)+dv.getUint16(entry.off+28,true);
 const raw=buf.slice(start,start+entry.csize);
 let xml;
 if(entry.method===0)xml=new TextDecoder().decode(raw);
 else if(typeof DecompressionStream==='undefined')throw new Error('браузер не умеет распаковывать docx');
 else xml=await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text();
 const text=xml.replace(/<w:tab\/>/g,'\t').replace(/<w:br\/>/g,'\n').replace(/<\/w:p>/g,'\n').replace(/<[^>]+>/g,'').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&quot;/g,'"').replace(/&apos;/g,"'").replace(/&amp;/g,'&').trim();
 if(!text)throw new Error('в документе нет текста');
 return {kind:'text',name:f.name||'document.docx',text:text.slice(0,60000)+(text.length>60000?'\n…(обрезано)':'')};
}

/* ---------- отправка ---------- */
function startUser(text){
 active='Чат';
 const atts=pending;pending=[];
 const m={role:'user',text};
 if(atts.length){m.files=atts.map(a=>({k:a.kind,n:a.name}));m.thumbs=atts.map(a=>a.thumb).filter(Boolean);}
 messages.push(m);stick=true;saveCurrent();reply(atts);
}
function quick(text){if(typing||busy)return;startUser(text);}
function send(){
 const input=document.getElementById('prompt');if(!input||busy)return;
 const text=input.value.trim();if((!text&&!pending.length)||typing)return;
 input.value='';startUser(text||'Проанализируй вложение.');
}
function packAtt(a){
 if(a.kind==='image')return {kind:'image',name:a.name,data:a.data};
 if(a.kind==='video')return {kind:'video',name:a.name,frames:a.frames,dur:a.dur};
 return {kind:'text',name:a.name,text:a.text};
}
function reply(atts){
 typing=true;render();
 const my=++reqId;const c=new AbortController();ctrl=c;
 const payload=messages.slice(-12).map(m=>({role:m.role,text:m.text}));
 const body={messages:payload};if(atts&&atts.length)body.attachments=atts.map(packAtt);
 const timer=setTimeout(()=>c.abort(),150000);
 fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:c.signal})
 .then(r=>r.text().then(t=>{try{return JSON.parse(t);}catch(e){return {reply:'Ошибка сервера ('+r.status+'): '+t.slice(0,200)};}}))
 .then(d=>{if(my!==reqId)return;messages.push({role:'bot',text:d.reply||'Пустой ответ',img:d.img});stick=true;speak(d.reply);})
 .catch(e=>{if(my!==reqId)return;messages.push({role:'bot',text:(e&&e.name==='AbortError')?'Сервер отвечает слишком долго.':'Нет связи с сервером.'});stick=true;})
 .finally(()=>{clearTimeout(timer);if(my!==reqId)return;typing=false;ctrl=null;saveCurrent();render();});
}
function fitHeight(){const h=(window.visualViewport&&window.visualViewport.height)||window.innerHeight;document.documentElement.style.setProperty('--app-h',h+'px');}
fitHeight();window.addEventListener('resize',fitHeight);
if(window.visualViewport)window.visualViewport.addEventListener('resize',fitHeight);
try { render(); updateHistory(); }
catch(err) {
 const v=document.getElementById('view');
 if(v) v.innerHTML='<div style="margin:28px 18px;padding:18px;border:1px solid #704b80;border-radius:14px;background:#17111f;color:#f4eff8"><b style="color:#d4b3ff">Purple: не удалось отрисовать экран</b><p style="color:#c8bdcf;font-size:13px;line-height:1.5">'+String(err && err.message || err).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))+'</p><button onclick="location.reload()" style="background:#7650b5;color:white;border:0;padding:10px 14px;border-radius:9px">Перезагрузить</button></div>';
 console.error(err);
}
</script>
</body>
</html>"""




# ---------- Сеть ----------
def http_json(url, data=None, headers=None, timeout=15, retries=1):
    hdrs = {"User-Agent": UA}
    hdrs.update(headers or {})
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.5)
                continue
            raise RuntimeError(f"HTTP {e.code}: {body}")


# ---------- Калькулятор (без eval) ----------
_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 100:
            raise ValueError("слишком большая степень")
        return _OPS[type(node.op)](a, b)
    raise ValueError("недопустимое выражение")


def _fmt(x):
    if isinstance(x, float):
        if x != x or x in (float("inf"), float("-inf")):
            raise ValueError("результат слишком большой")
        x = round(x, 10)
        if x == int(x) and abs(x) < 1e15:
            x = int(x)
    return x


def calc(expr):
    return _fmt(_eval(ast.parse(expr, mode="eval")))


def try_calc(text):
    s = text.strip()
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*%\s*от\s*(\d+(?:[.,]\d+)?)\s*[?=]*", s, flags=re.I)
    if m:
        a = float(m.group(1).replace(",", "."))
        b = float(m.group(2).replace(",", "."))
        return f"{m.group(1)}% от {m.group(2)} = {_fmt(a * b / 100)}"
    t = re.sub(r"^(посчитай|вычисли|сколько будет|calc)\s*", "", s, flags=re.I)
    t = t.rstrip("=? ").replace(",", ".").replace("^", "**").replace("×", "*").replace("÷", "/")
    if (len(t) <= 200 and re.fullmatch(r"[\d\s+\-*/().%]+", t)
            and re.search(r"[\d)]\s*[+\-*/%]", t)):
        try:
            return f"{t} = {calc(t)}"
        except ZeroDivisionError:
            return "Делить на ноль нельзя."
        except SyntaxError:
            return None  # не выражение (телефон, дата…) — пусть ответит LLM
        except Exception as e:
            return f"Не получилось посчитать: {e}"
    return None


# ---------- Время и дата ----------
_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
           "августа", "сентября", "октября", "ноября", "декабря"]
_DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def system_prompt():
    n = datetime.datetime.now()
    return f"{SYSTEM} Сегодня {_DAYS[n.weekday()]}, {n.day} {_MONTHS[n.month - 1]} {n.year} года."


def try_time(text):
    t = text.lower().strip(" ?!.")
    if len(t) > 60:
        return None
    n = datetime.datetime.now()
    if re.search(r"который час|сколько (?:сейчас )?времени|какое (?:сейчас )?время", t):
        return f"Сейчас {n:%H:%M}."
    if re.search(r"какое (?:сегодня )?число|какая (?:сегодня )?дата|какой (?:сегодня )?день|что за день", t):
        return f"Сегодня {_DAYS[n.weekday()]}, {n.day} {_MONTHS[n.month - 1]} {n.year} года."
    return None


# ---------- Погода (Open-Meteo, без ключа) ----------
WMO = {
    0: "ясно", 1: "преимущественно ясно", 2: "переменная облачность", 3: "пасмурно",
    45: "туман", 48: "изморозь", 51: "лёгкая морось", 53: "морось", 55: "сильная морось",
    56: "ледяная морось", 57: "сильная ледяная морось",
    61: "небольшой дождь", 63: "дождь", 65: "сильный дождь", 66: "ледяной дождь",
    67: "сильный ледяной дождь", 71: "небольшой снег", 73: "снег", 75: "сильный снег",
    77: "снежные зёрна", 80: "ливень", 81: "сильный ливень", 82: "очень сильный ливень",
    85: "снегопад", 86: "сильный снегопад", 95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом",
}
_ALIASES = {"питер": "Санкт-Петербург", "питере": "Санкт-Петербург", "спб": "Санкт-Петербург",
            "мск": "Москва", "екб": "Екатеринбург", "нск": "Новосибирск"}
_DAY_LABEL = {1: "завтра", 2: "послезавтра"}


def _city_variants(city):
    """Город может прийти в падеже («в Москве») — пробуем разные формы."""
    c = " ".join(city.split())
    if c.lower() in _ALIASES:
        return [_ALIASES[c.lower()]]
    words = c.split(" ")
    if words[0].lower().endswith("нем") and len(words) > 1:  # Нижнем Новгороде
        words[0] = words[0][:-3] + "ний"
    last, low = words[-1], words[-1].lower()
    tails = []
    if low.endswith("е"):
        tails = [last[:-1], last[:-1] + "а", last[:-1] + "я", last[:-1] + "ь"]
    elif low.endswith("и"):
        tails = [last[:-1] + "ь", last[:-1] + "а", last[:-1] + "я"]
    elif low.endswith("у"):
        tails = [last[:-1] + "а", last[:-1]]
    out = [c]
    for tl in tails:
        v = " ".join(words[:-1] + [tl])
        if len(tl) >= 3 and v not in out:
            out.append(v)
    return out


def _parse_weather(text):
    t = text.strip()
    if len(t) > 80 or not re.search(r"погод", t, flags=re.I):
        return None
    day = 2 if re.search(r"послезавтра", t, flags=re.I) else 1 if re.search(r"завтра", t, flags=re.I) else 0
    t = re.sub(r"\b(послезавтра|завтра|сегодня|сейчас|пожалуйста|какая|какова|покажи|скажи|узнай|"
               r"подскажи|мне|там|на улице)\b", " ", t, flags=re.I)
    m = re.search(r"погод\w*\s*(?:в|во|для|на|по)?\s*(.*)$", t, flags=re.I | re.S)
    city = (m.group(1) if m and m.group(1).strip() else t[:m.start()] if m else "")
    city = re.sub(r"^(?:в|во|для|на)\s+", "", city.strip(" ?!.,"), flags=re.I).strip(" ?!.,")
    return city, day


def _weather_openmeteo(city, day):
    p = None
    for name in _city_variants(city)[:5]:
        g = http_json("https://geocoding-api.open-meteo.com/v1/search?" +
                      urllib.parse.urlencode({"name": name, "count": 1, "language": "ru"}))
        if g.get("results"):
            p = g["results"][0]
            break
    if not p:
        raise LookupError(f"не нашёл город «{city}»")
    params = {"latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto"}
    place = p["name"] + (f", {p['country']}" if p.get("country") else "")
    if day:
        params.update({
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                     "precipitation_probability_max,wind_speed_10m_max",
            "forecast_days": 3})
        d = http_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params))["daily"]
        desc = WMO.get(d["weather_code"][day], "без описания").capitalize()
        return (f"Погода {_DAY_LABEL[day]}: {place}\n"
                f"{desc}, от {d['temperature_2m_min'][day]}°C до {d['temperature_2m_max'][day]}°C\n"
                f"Вероятность осадков {d['precipitation_probability_max'][day]}%, "
                f"ветер до {d['wind_speed_10m_max'][day]} км/ч")
    params["current"] = ("temperature_2m,apparent_temperature,relative_humidity_2m,"
                         "wind_speed_10m,weather_code")
    w = http_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params))["current"]
    return (f"Погода: {place}\n"
            f"{WMO.get(w['weather_code'], 'без описания').capitalize()}, {w['temperature_2m']}°C "
            f"(ощущается как {w['apparent_temperature']}°C)\n"
            f"Влажность {w['relative_humidity_2m']}%, ветер {w['wind_speed_10m']} км/ч")


def _weather_wttr(city, day):
    """Запасной источник (wttr.in): работает, когда Open-Meteo не отвечает с адреса хостинга."""
    d = http_json("https://wttr.in/" + urllib.parse.quote(city) + "?format=j1&lang=ru", timeout=20)

    def first(x, key):
        v = (x.get(key) or [{}])
        return (v[0] or {}).get("value") if isinstance(v, list) and v else None

    def desc(x):
        return first(x, "lang_ru") or first(x, "weatherDesc") or "без описания"

    area = (d.get("nearest_area") or [{}])[0]
    place = (first(area, "areaName") or city) + (f", {first(area, 'country')}" if first(area, "country") else "")
    if day:
        w = d["weather"][day]
        hourly = w.get("hourly") or []
        mid = hourly[4] if len(hourly) > 4 else (hourly[0] if hourly else {})
        rain = max([int(h.get("chanceofrain") or 0) for h in hourly] or [0])
        wind = max([int(h.get("windspeedKmph") or 0) for h in hourly] or [0])
        return (f"Погода {_DAY_LABEL[day]}: {place}\n"
                f"{desc(mid).capitalize()}, от {w['mintempC']}°C до {w['maxtempC']}°C\n"
                f"Вероятность осадков {rain}%, ветер до {wind} км/ч")
    c = d["current_condition"][0]
    return (f"Погода: {place}\n"
            f"{desc(c).capitalize()}, {c['temp_C']}°C (ощущается как {c['FeelsLikeC']}°C)\n"
            f"Влажность {c['humidity']}%, ветер {c['windspeedKmph']} км/ч")


def try_weather(text):
    parsed = _parse_weather(text)
    if not parsed:
        return None
    city, day = parsed
    if not city:
        return "Напишите город, например: «погода в Москве»."
    errors = []
    for name, fn in (("Open-Meteo", _weather_openmeteo), ("wttr.in", _weather_wttr)):
        try:
            return fn(city, day)
        except Exception as e:
            errors.append(f"{name}: {str(e)[:120]}")
    return "Не удалось получить погоду. " + " | ".join(errors)


# ---------- LLM ----------
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Модели с «зрением» на Groq меняются; если первая недоступна, пробуем следующие.
VISION_MODELS = list(dict.fromkeys([
    (os.environ.get("GROQ_VISION_MODEL") or "qwen/qwen3.8-27b").strip(),
    "qwen/qwen3.6-27b",
    "meta-llama/llama-4-scout-17b-16e-instruct",
]))
TEXT_CAP = 24000        # символов из файлов на одно сообщение (лимиты токенов у Groq небольшие)
MAX_IMAGES = 5          # Groq принимает не больше 5 картинок за запрос
MAX_IMAGE_BYTES = 3_800_000


def _strip_think(t):
    return re.sub(r"<think>.*?</think>", "", t or "", flags=re.S).strip()


def _groq_post(body):
    d = http_json(GROQ_URL, data=json.dumps(body).encode("utf-8"),
                  headers={"content-type": "application/json",
                           "authorization": "Bearer " + GROQ_API_KEY},
                  timeout=90)
    ch = d["choices"][0]
    return _strip_think((ch.get("message") or {}).get("content")), ch.get("finish_reason")


def _groq_chat(msgs, system, max_tokens=2048, effort="low"):
    body = {"model": GROQ_MODEL, "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}] + msgs}
    if "gpt-oss" in GROQ_MODEL:
        body["reasoning_effort"] = effort  # иначе «размышления» съедают лимит токенов
    return _groq_post(body)


def _claude_chat(msgs, system, max_tokens=1500):
    d = http_json("https://api.anthropic.com/v1/messages",
                  data=json.dumps({"model": ANTHROPIC_MODEL, "max_tokens": max_tokens,
                                   "system": system, "messages": msgs}).encode("utf-8"),
                  headers={"content-type": "application/json", "x-api-key": ANTHROPIC_API_KEY,
                           "anthropic-version": "2023-06-01"},
                  timeout=90)
    return "".join(b.get("text", "") for b in d.get("content", [])).strip()


def _clean_history(history):
    msgs = []
    for m in history[-12:]:
        if not isinstance(m, dict):
            continue
        role = "assistant" if m.get("role") == "bot" else "user"
        text = str(m.get("text", "")).strip()[:4000]
        if not text:
            continue
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] += "\n" + text
        else:
            msgs.append({"role": role, "content": text})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def _ask_text(msgs):
    if not msgs:
        return "Пустой запрос."
    system = system_prompt()
    errors = []
    if GROQ_API_KEY:
        try:
            text, finish = _groq_chat(msgs, system)
            if text:
                return text + ("\n\n[ответ обрезан по лимиту]" if finish == "length" else "")
            errors.append("Groq вернул пустой ответ")
        except Exception as e:
            errors.append(f"Ошибка запроса к Groq: {e}")
    if ANTHROPIC_API_KEY:  # запасной вариант, если Groq не ответил
        try:
            text = _claude_chat(msgs, system)
            if text:
                return text
            errors.append("Claude вернул пустой ответ")
        except Exception as e:
            errors.append(f"Ошибка запроса к Claude: {e}")
    return "\n".join(errors) or "Нет ключа для LLM."


def ask_llm(history):
    return _ask_text(_clean_history(history))


# ----- вложения: картинки, кадры видео, текст файлов -----
_IMG_RE = re.compile(r"^data:image/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")


def _prepare_attachments(atts):
    """-> (тексты файлов, картинки [(имя, data-url)], заметки для модели)."""
    texts, images, notes = [], [], []
    for a in atts[:8]:
        if not isinstance(a, dict):
            continue
        kind, name = a.get("kind"), str(a.get("name") or "файл")[:100]
        if kind == "text":
            texts.append((name, str(a.get("text") or "")))
        elif kind == "image":
            d = a.get("data")
            if isinstance(d, str) and _IMG_RE.match(d):
                images.append((name, d))
                notes.append(f"изображение {len(images)}: «{name}»")
        elif kind == "video":
            frames = [f for f in (a.get("frames") or [])[:MAX_IMAGES] if isinstance(f, str) and _IMG_RE.match(f)]
            if frames:
                first = len(images) + 1
                images.extend((name, f) for f in frames)
                dur = a.get("dur")
                dur_s = f", длительность {int(dur)} с" if isinstance(dur, (int, float)) and dur else ""
                notes.append(f"изображения {first}–{len(images)}: кадры из видео «{name}»{dur_s}, "
                             "по порядку времени (звук недоступен)")
    return texts, images, notes


def _compose_prompt(prompt, texts, notes, dropped):
    parts = [prompt]
    if notes:
        parts.append("Вложения: " + "; ".join(notes) + ".")
    if dropped:
        parts.append(f"(лишние картинки не поместились и отброшены: {dropped})")
    budget = TEXT_CAP
    for name, t in texts:
        piece = t[:max(budget, 0)]
        budget -= len(piece)
        cut = "\n…(файл обрезан по лимиту)" if len(piece) < len(t) else ""
        parts.append(f"\n--- Файл «{name}» ---\n{piece}{cut}\n--- конец файла ---")
    return "\n".join(parts)


def _claude_blocks(prompt, images):
    blocks = []
    for _, d in images:
        media, _, b64 = d[5:].partition(";base64,")
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": b64}})
    blocks.append({"type": "text", "text": prompt})
    return blocks


def ask_vision(hist, prompt, images):
    system = system_prompt()
    errors = []
    if GROQ_API_KEY:
        content = [{"type": "text", "text": prompt}] + \
                  [{"type": "image_url", "image_url": {"url": d}} for _, d in images]
        msgs = hist + [{"role": "user", "content": content}]
        for model in VISION_MODELS:
            try:
                text, finish = _groq_post({"model": model, "max_completion_tokens": 3000,
                                           "messages": [{"role": "system", "content": system}] + msgs})
                if text:
                    return text + ("\n\n[ответ обрезан по лимиту]" if finish == "length" else "")
                errors.append(f"{model}: пустой ответ")
            except Exception as e:
                errors.append(f"{model}: {str(e)[:150]}")
    if ANTHROPIC_API_KEY:
        try:
            text = _claude_chat(hist + [{"role": "user", "content": _claude_blocks(prompt, images)}], system)
            if text:
                return text
            errors.append("Claude: пустой ответ")
        except Exception as e:
            errors.append(f"Claude: {str(e)[:150]}")
    if not (GROQ_API_KEY or ANTHROPIC_API_KEY):
        return "Для анализа картинок нужен ключ Groq (или Claude)."
    return "Не удалось разобрать картинку.\n" + "\n".join(errors)


def answer_with_attachments(msgs, atts):
    cur = str(msgs[-1].get("text", "")).strip()[:4000] or "Проанализируй вложение."
    texts, images, notes = _prepare_attachments(atts)
    if not (texts or images):
        return "Не получилось прочитать вложения. Попробуйте другой файл."
    dropped = max(0, len(images) - MAX_IMAGES)
    images = images[:MAX_IMAGES]
    if sum(len(d) for _, d in images) > MAX_IMAGE_BYTES:
        return "Картинки слишком тяжёлые. Прикрепите меньше или файлы поменьше."
    prompt = _compose_prompt(cur, texts, notes, dropped)
    hist = _clean_history(msgs[:-1][-10:])
    while hist and hist[-1]["role"] == "user":
        hist.pop()
    if images:
        return ask_vision(hist, prompt, images)
    return _ask_text(hist + [{"role": "user", "content": prompt}])


# ---------- Картинки (Cloudflare Workers AI) ----------
_img_cache = {}
_img_lock = threading.Lock()


def _to_english_prompt(prompt):
    """FLUX лучше понимает английский — переводим описание через Groq (если есть ключ)."""
    if not GROQ_API_KEY or not re.search(r"[а-яё]", prompt, flags=re.I):
        return prompt
    try:
        text, _ = _groq_chat(
            [{"role": "user", "content": prompt}],
            "Translate the user's image description into a concise, vivid English prompt for an "
            "image generator. Output only the prompt, without quotes or comments.", max_tokens=400)
        return text.strip().strip('"“”')[:500] or prompt
    except Exception:
        return prompt


def _fetch_cloudflare_image(prompt, seed):
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        raise RuntimeError("Cloudflare не настроен: впишите Account ID и API-токен в начале файла.")
    if not re.fullmatch(r"[\w-]+", CLOUDFLARE_ACCOUNT_ID):
        raise RuntimeError("Неверный CLOUDFLARE_ACCOUNT_ID.")
    url = ("https://api.cloudflare.com/client/v4/accounts/" + CLOUDFLARE_ACCOUNT_ID
           + "/ai/run/" + CLOUDFLARE_IMAGE_MODEL)
    payload = json.dumps({"prompt": prompt, "steps": 4}).encode("utf-8")  # seed модель не принимает
    req = urllib.request.Request(url, data=payload, headers={
        "Authorization": "Bearer " + CLOUDFLARE_API_TOKEN,
        "Content-Type": "application/json",
        "User-Agent": UA,
    }, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            response = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Cloudflare HTTP {e.code}: {detail}")
    except Exception as e:
        raise RuntimeError(f"Ошибка Cloudflare: {e}")

    image_b64 = (response.get("result") or {}).get("image")
    if not image_b64:
        raise RuntimeError("Cloudflare не вернул изображение: "
                           + str(response.get("errors", "неизвестная ошибка"))[:300])
    try:
        data = base64.b64decode(image_b64)
    except Exception as e:
        raise RuntimeError(f"Не удалось декодировать изображение Cloudflare: {e}")
    return data, ("image/png" if data.startswith(b"\x89PNG") else "image/jpeg")


def gen_image(prompt, seed):
    key = (prompt, seed)
    with _img_lock:
        hit = _img_cache.get(key)
    if hit:
        return hit
    # Сетевой вызов — вне блокировки, чтобы запросы не стояли друг за другом.
    res = _fetch_cloudflare_image(_to_english_prompt(prompt), seed)
    with _img_lock:
        if len(_img_cache) >= 20:
            _img_cache.pop(next(iter(_img_cache)))
        _img_cache[key] = res
    return res


def try_image(text):
    m = (re.match(r"^\s*нарису\w*\s*(?:мне\s*)?(.+)", text, flags=re.I | re.S) or
         re.match(r"^\s*(?:сгенери\w*|созда\w*|сдела\w*|generate|create|make|draw)\s*(?:мне\s*)?"
                  r"(?:картинк\w*|изображени\w*|image|picture)\s*[:\-—]?\s*(.+)", text, flags=re.I | re.S))
    if not m:
        return None
    if not (CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN):
        return ("Генерация картинок не настроена: впишите CLOUDFLARE_ACCOUNT_ID и "
                "CLOUDFLARE_API_TOKEN в начале файла.")
    prompt = m.group(1).strip()[:500]
    seed = random.randint(1, 999999)
    return {"reply": f"Рисую: {prompt}",
            "img": "/api/image?" + urllib.parse.urlencode({"p": prompt, "s": seed})}


# ---------- Выбор ответа ----------
def answer(history, attachments=None):
    msgs = [m for m in history if isinstance(m, dict)]
    text = str(msgs[-1].get("text", "")) if msgs else ""
    if attachments:
        return answer_with_attachments(msgs, attachments)
    if not text.strip():
        return "Пустой запрос."
    for fn in (try_image, try_time, try_calc, try_weather):
        r = fn(text)
        if r:
            return r
    if GROQ_API_KEY or ANTHROPIC_API_KEY:
        return ask_llm(msgs)
    return ("Я умею считать («2+2*3»), показывать погоду («погода в Москве») и время. "
            "Чтобы отвечать на любые вопросы, впишите GROQ_API_KEY (или ANTHROPIC_API_KEY) "
            "в файл config.json рядом со скриптом.")


# ---------- HTTP-сервер ----------
CSP = ("default-src 'self'; script-src 'unsafe-inline' https://cdnjs.cloudflare.com; "
       "style-src 'unsafe-inline'; img-src 'self' blob: data:; media-src blob:; "
       "connect-src 'self' https://cdnjs.cloudflare.com; worker-src blob:; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")


# ---------- Пользователи и управление через Telegram ----------
# Вход на сайт: имя + код. Вам в Telegram приходит карточка человека с кнопками:
# отключить / включить, лимит сообщений в день, картинки вкл/выкл, удалить.
ACCESS_CODE = (os.environ.get("ACCESS_CODE") or ACCESS_PASSWORD).strip()
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
UPSTASH_URL = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
UPSTASH_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
PUBLIC_URL = (os.environ.get("PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")


def _int_env(name, default):
    try:
        return int((os.environ.get(name) or "").strip() or default)
    except ValueError:
        return default


ADMIN_ID = _int_env("ADMIN_ID", 0)          # ваш Telegram-ID (бот покажет его сам)
DEFAULT_LIMIT = _int_env("DEFAULT_LIMIT", 50)   # сообщений в день новому человеку (0 = без лимита)
IMAGE_DAILY_MAX = _int_env("IMAGE_DAILY_MAX", 10)  # картинок в день на человека
MAX_USERS = _int_env("MAX_USERS", 200)
MAX_CHAT_BODY = 14_000_000                  # запрос чата с картинками (сжатыми в браузере)
TZ_HOURS = _int_env("TZ_HOURS", 7)          # ваш часовой пояс для времени в карточках

STATE_KEY = "purple:state"
TG_SECRET = hmac.new((TG_TOKEN or "none").encode("utf-8"), b"purple-webhook", hashlib.sha256).hexdigest()[:40]
_COOKIE_KEY = hashlib.sha256(("purple-cookie|" + ACCESS_CODE + "|" + TG_TOKEN).encode("utf-8")).digest()

STATE = {"users": {}, "codes": {}}
_state_lock = threading.RLock()
_save_lock = threading.Lock()
_dirty = False
_fails = []  # время неудачных попыток входа


def _now():
    return int(time.time())


def _today():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def _fmt_ts(ts):
    dt = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) + datetime.timedelta(hours=TZ_HOURS)
    return dt.strftime("%d.%m %H:%M")


# ----- хранилище (Upstash Redis по HTTP; без него данные живут до перезапуска) -----
def _redis(cmd):
    if not (UPSTASH_URL and UPSTASH_TOKEN):
        return None
    d = http_json(UPSTASH_URL, data=json.dumps(cmd).encode("utf-8"),
                  headers={"Authorization": "Bearer " + UPSTASH_TOKEN, "Content-Type": "application/json"},
                  timeout=8, retries=0)
    return d.get("result")


def load_state():
    global STATE
    try:
        raw = _redis(["GET", STATE_KEY])
        if raw:
            d = json.loads(raw)
            if isinstance(d, dict):
                with _state_lock:
                    STATE = {"users": d.get("users") or {}, "codes": d.get("codes") or {}}
                print("Загружено пользователей:", len(STATE["users"]))
    except Exception as e:
        print("Не удалось загрузить данные из Upstash:", str(e)[:150])


def save_state():
    global _dirty
    if not (UPSTASH_URL and UPSTASH_TOKEN):
        _dirty = False
        return
    with _save_lock:
        with _state_lock:
            snap = json.dumps(STATE, ensure_ascii=False)
            _dirty = False
        try:
            _redis(["SET", STATE_KEY, snap])
        except Exception as e:
            _dirty = True
            print("Не удалось сохранить данные в Upstash:", str(e)[:150])


def touch():
    global _dirty
    _dirty = True


def _flusher():
    while True:
        time.sleep(20)
        if _dirty:
            save_state()


# ----- пользователи -----
def _roll(u):
    t = _today()
    if u.get("day") != t:
        u["day"], u["used"], u["imgs"] = t, 0, 0


def new_user(name):
    uid = secrets.token_hex(4)
    u = {"name": name, "enabled": True, "limit": DEFAULT_LIMIT, "images": True,
         "created": _now(), "seen": _now(), "day": _today(), "used": 0, "imgs": 0}
    with _state_lock:
        STATE["users"][uid] = u
    save_state()
    return uid


def _sign(uid):
    return hmac.new(_COOKIE_KEY, uid.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def make_cookie(uid):
    return f"{uid}.{_sign(uid)}"


def user_from_cookie(value):
    uid, _, sig = (value or "").partition(".")
    if not uid or not hmac.compare_digest(sig.encode("utf-8", "replace"), _sign(uid).encode("utf-8")):
        return None, None
    with _state_lock:
        u = STATE["users"].get(uid)
    return (uid, u) if u else (None, None)


def consume_code(code):
    """Одноразовый код, созданный командой /newcode."""
    code = code.strip().upper()
    if not code:
        return False
    now = _now()
    with _state_lock:
        for c in [c for c, exp in STATE["codes"].items() if exp < now]:
            del STATE["codes"][c]
        for c in list(STATE["codes"]):
            if hmac.compare_digest(c.encode(), code.encode("utf-8", "replace")):
                del STATE["codes"][c]
                touch()
                save_state()
                return True
    return False


def use_message(u):
    with _state_lock:
        _roll(u)
        if u["limit"] and u["used"] >= u["limit"]:
            return f"Дневной лимит сообщений ({u['limit']}) исчерпан. Попробуйте завтра."
        u["used"] += 1
        u["seen"] = _now()
        touch()
    return None


def use_image(u):
    with _state_lock:
        _roll(u)
        if u["imgs"] >= IMAGE_DAILY_MAX:
            return f"Дневной лимит картинок ({IMAGE_DAILY_MAX}) исчерпан."
        u["imgs"] += 1
        touch()
    return None


# ----- Telegram -----
def tg(method, **params):
    if not TG_TOKEN:
        return None
    try:
        return http_json(f"https://api.telegram.org/bot{TG_TOKEN}/{method}",
                         data=json.dumps(params).encode("utf-8"),
                         headers={"Content-Type": "application/json"}, timeout=15, retries=0)
    except Exception as e:
        print("Telegram:", method, str(e)[:200])
        return None


def tg_send(chat_id, text, kb=None):
    p = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if kb:
        p["reply_markup"] = kb
    return tg("sendMessage", **p)


def card_text(uid, u):
    with _state_lock:
        _roll(u)
        lim = "без лимита" if not u["limit"] else f"{u['limit']} в день"
        return (f"👤 <b>{html.escape(u['name'])}</b>  <code>{uid}</code>\n"
                f"Статус: {'✅ активен' if u['enabled'] else '⛔ отключён'}\n"
                f"Сообщений сегодня: {u['used']} (лимит: {lim})\n"
                f"Картинки: {'вкл' if u['images'] else 'выкл'} (сегодня {u['imgs']}/{IMAGE_DAILY_MAX})\n"
                f"Первый вход: {_fmt_ts(u['created'])}\n"
                f"Последняя активность: {_fmt_ts(u['seen'])}\n"
                f"Лимит сообщений в день — кнопками ниже.")


def card_kb(uid, u):
    on = u["enabled"]
    limits = [("10", "l10", 10), ("30", "l30", 30), ("100", "l100", 100), ("∞", "l0", 0)]
    return {"inline_keyboard": [
        [{"text": "⛔ Отключить" if on else "✅ Включить", "callback_data": f"{'off' if on else 'on'}:{uid}"}],
        [{"text": ("✓ " if u["limit"] == v else "") + t, "callback_data": f"{a}:{uid}"} for t, a, v in limits],
        [{"text": "🖼 Картинки: " + ("вкл" if u["images"] else "выкл"), "callback_data": f"img:{uid}"}],
        [{"text": "🗑 Удалить", "callback_data": f"del:{uid}"},
         {"text": "🔄 Обновить", "callback_data": f"ref:{uid}"}],
    ]}


def notify_login(uid):
    if not (TG_TOKEN and ADMIN_ID):
        return
    with _state_lock:
        u = STATE["users"].get(uid)
    if u:
        tg_send(ADMIN_ID, "🔔 <b>Новый вход</b>\n" + card_text(uid, u), card_kb(uid, u))


HELP_TEXT = ("Я сообщаю о входах на сайт и даю управлять людьми.\n\n"
             "/users — список пользователей\n"
             "/newcode — одноразовый код (на 24 часа)\n"
             "/help — эта подсказка\n\n"
             "Когда кто-то входит, я пришлю карточку с кнопками.")


def handle_message(msg):
    frm = (msg.get("from") or {}).get("id")
    chat = (msg.get("chat") or {}).get("id")
    text = (msg.get("text") or "").strip()
    if not chat:
        return
    if not ADMIN_ID or frm != ADMIN_ID:
        tg_send(chat, f"Этот бот приватный. Ваш Telegram-ID: <code>{frm}</code>")
        return
    cmd = text.split()[0].split("@")[0].lower() if text else ""
    if cmd == "/users":
        with _state_lock:
            items = sorted(STATE["users"].items(), key=lambda kv: kv[1].get("seen", 0), reverse=True)
            total = len(items)
            items = items[:30]
            btns = [{"text": ("✅ " if u["enabled"] else "⛔ ") + u["name"][:24], "callback_data": f"card:{uid}"}
                    for uid, u in items]
        if not btns:
            return tg_send(chat, "Пока никто не входил.")
        rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
        tg_send(chat, f"Пользователи: {total}. Сначала последние по активности:", {"inline_keyboard": rows})
    elif cmd == "/newcode":
        code = "".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(8))
        with _state_lock:
            STATE["codes"][code] = _now() + 86400
        save_state()
        tg_send(chat, f"Одноразовый код: <code>{code}</code>\nДействует 24 часа и сработает один раз.")
    else:
        tg_send(chat, HELP_TEXT)


def handle_callback(cb):
    cid = cb.get("id")
    if (cb.get("from") or {}).get("id") != ADMIN_ID or not ADMIN_ID:
        tg("answerCallbackQuery", callback_query_id=cid, text="Нет доступа")
        return
    act, _, uid = (cb.get("data") or "").partition(":")
    m = cb.get("message") or {}
    chat, mid = (m.get("chat") or {}).get("id"), m.get("message_id")
    with _state_lock:
        u = STATE["users"].get(uid)
    if not u:
        tg("answerCallbackQuery", callback_query_id=cid, text="Пользователь не найден")
        if chat and mid:
            tg("editMessageText", chat_id=chat, message_id=mid, text="Пользователь удалён.")
        return
    note = "Готово"
    if act == "card":
        tg("answerCallbackQuery", callback_query_id=cid)
        tg_send(chat, card_text(uid, u), card_kb(uid, u))
        return
    if act == "del":
        tg("answerCallbackQuery", callback_query_id=cid)
        kb = {"inline_keyboard": [[{"text": "Да, удалить", "callback_data": f"delok:{uid}"},
                                   {"text": "Отмена", "callback_data": f"ref:{uid}"}]]}
        tg("editMessageText", chat_id=chat, message_id=mid, parse_mode="HTML",
           text=f"Удалить <b>{html.escape(u['name'])}</b>? Доступ пропадёт сразу.", reply_markup=kb)
        return
    with _state_lock:
        if act == "off":
            u["enabled"], note = False, "Отключён"
        elif act == "on":
            u["enabled"], note = True, "Включён"
        elif act in ("l10", "l30", "l100", "l0"):
            u["limit"], note = int(act[1:]), "Лимит изменён"
        elif act == "img":
            u["images"] = not u["images"]
            note = "Картинки включены" if u["images"] else "Картинки выключены"
        elif act == "delok":
            STATE["users"].pop(uid, None)
            note = "Удалён"
        elif act == "ref":
            note = "Обновлено"
    save_state()
    tg("answerCallbackQuery", callback_query_id=cid, text=note)
    if act == "delok":
        tg("editMessageText", chat_id=chat, message_id=mid, text="🗑 Пользователь удалён.")
    else:
        tg("editMessageText", chat_id=chat, message_id=mid, text=card_text(uid, u),
           parse_mode="HTML", reply_markup=card_kb(uid, u))


def handle_update(upd):
    try:
        if upd.get("callback_query"):
            handle_callback(upd["callback_query"])
        elif upd.get("message"):
            handle_message(upd["message"])
    except Exception as e:
        print("Ошибка обработки Telegram-обновления:", str(e)[:200])


def setup_telegram():
    time.sleep(1.5)
    if not TG_TOKEN:
        print("Telegram: токен не задан — уведомления и управление отключены.")
        return
    if not ADMIN_ID:
        print("Telegram: ADMIN_ID не задан. Напишите боту любое сообщение — он покажет ваш ID.")
    if not PUBLIC_URL:
        print("Telegram: не знаю адрес сайта. Задайте переменную PUBLIC_URL (https://имя.onrender.com).")
        return
    r = tg("setWebhook", url=f"{PUBLIC_URL}/telegram/{TG_SECRET}", secret_token=TG_SECRET,
           allowed_updates=["message", "callback_query"])
    print("Telegram webhook:", "установлен" if r and r.get("ok") else "ОШИБКА")
    tg("setMyCommands", commands=[{"command": "users", "description": "Список пользователей"},
                                  {"command": "newcode", "description": "Одноразовый код"},
                                  {"command": "help", "description": "Помощь"}])


# ---------- HTTP-сервер ----------
LOGIN_CSP = ("default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
             "base-uri 'none'; frame-ancestors 'none'")
_PAGE_CSS = (
    "*{box-sizing:border-box}html,body{min-height:100%;margin:0}"
    "body{min-height:100dvh;display:grid;place-items:center;padding:24px;overflow:hidden;"
    "background:#08080b;color:#eeedf2;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif}"
    "body:before{content:'';position:fixed;inset:0;pointer-events:none;"
    "background:radial-gradient(ellipse at 50% 45%,rgba(91,65,122,.10),transparent 58%)}"
    "form,.box{position:relative;width:min(88vw,360px);display:flex;flex-direction:column;gap:15px;"
    "padding:30px 26px;border:1px solid #282530;border-radius:13px;"
    "background:#101015;box-shadow:0 24px 70px rgba(0,0,0,.48)}"
    "h1{font-size:23px;letter-spacing:-.6px;font-weight:620;margin:0 0 8px}"
    "input,button{width:100%;font:inherit;font-size:15px;padding:14px 15px;border-radius:9px;"
    "border:1px solid #302c37;background:#0b0a0f;color:inherit;outline:none;"
    "transition:border-color .2s ease,background .2s ease,transform .2s ease}"
    "input::placeholder{color:#77727f}"
    "input:-webkit-autofill,input:-webkit-autofill:hover,input:-webkit-autofill:focus{ -webkit-text-fill-color:#eeedf2!important; -webkit-box-shadow:0 0 0 1000px #0b0a0f inset!important; box-shadow:0 0 0 1000px #0b0a0f inset!important; caret-color:#eeedf2!important; transition:background-color 99999s ease-out 0s}"
    "input{color-scheme:dark}"
    "input:focus{border-color:#7650a8;background:#0e0c13;box-shadow:0 0 0 2px rgba(152,112,216,.08)}"
    "button{background:#7650a8;border:1px solid #7650a8;font-weight:570;cursor:pointer}"
    "button:hover{background:#8560b7;transform:translateY(-1px)}button:active{transform:scale(.99)}"
    ".err{color:#e58d98;font-size:14px;min-height:18px}"
    "p{color:#a6a1ad;line-height:1.5;margin:0}"
    "body:after{content:'';position:fixed;inset:0;pointer-events:none;background:radial-gradient(1px 1px at 18% 22%,rgba(220,194,255,.7) 50%,transparent 100%),radial-gradient(1px 1px at 82% 30%,rgba(220,194,255,.55) 50%,transparent 100%),radial-gradient(1px 1px at 70% 82%,rgba(220,194,255,.45) 50%,transparent 100%);animation:loginStars 18s ease-in-out infinite alternate}"
    "@keyframes loginStars{to{transform:translate3d(8px,-12px,0);opacity:.45}}"
    "form{animation:loginIn .85s cubic-bezier(.2,.8,.2,1) both;backdrop-filter:blur(16px);background:rgba(16,14,22,.88)}"
    "form:before{content:'✳';width:58px;height:58px;display:grid;place-items:center;align-self:center;margin:0 0 2px;border-radius:50%;font-size:27px;color:#eadcff;background:radial-gradient(circle at 35% 28%,#8060a6,#261c36 70%);box-shadow:0 0 32px rgba(144,93,193,.3),inset 0 1px rgba(255,255,255,.2);animation:loginOrb 5s ease-in-out infinite}"
    "@keyframes loginIn{from{opacity:0;transform:translateY(20px) scale(.97);filter:blur(7px)}to{opacity:1;transform:none;filter:blur(0)}}"
    "@keyframes loginOrb{50%{transform:translateY(-7px);box-shadow:0 0 48px rgba(144,93,193,.42)}}"
    "h1{text-align:center;margin-bottom:3px}form h1:after{content:'AI для идей, задач и работы';display:block;margin-top:9px;font-size:12px;letter-spacing:.2px;font-weight:400;color:#92889e}"
    "@media(prefers-reduced-motion:reduce){*,*:before,*:after{transition:none!important;animation:none!important}}"
)
LOGIN_HTML = ('<!DOCTYPE html><html lang="ru"><head><meta charset="UTF-8"><meta name="viewport" '
              'content="width=device-width, initial-scale=1.0"><meta name="theme-color" content="#08080b">'
              '<title>Вход</title><style>' + _PAGE_CSS + '</style></head><body><form method="post" action="/login">'
              '<h1>PURPLE</h1><input name="name" placeholder="Ваше имя" maxlength="40" value="__NAME__" '
              'autocomplete="nickname" required><input name="code" placeholder="Код доступа" autocomplete="off" '
              'autocapitalize="characters" required><div class="err">__ERR__</div>'
              '<button type="submit">Войти</button></form></body></html>')
BLOCKED_HTML = ('<!DOCTYPE html><html lang="ru"><head><meta charset="UTF-8"><meta name="viewport" '
                'content="width=device-width, initial-scale=1.0"><title>Доступ отключён</title><style>'
                + _PAGE_CSS + '</style></head><body><div class="box"><h1>⛔ Доступ отключён</h1>'
                '<p>Администратор отключил ваш доступ.</p></div></body></html>')


class Handler(BaseHTTPRequestHandler):
    server_version = "PurpleAssistant/3.0"

    # Защита от чужих сайтов: страница в браузере не должна дёргать API от своего имени.
    def _host_ok(self):
        if PUBLIC:
            return True
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in LOCAL_HOSTS  # защита от DNS rebinding

    def _local_request(self):
        if not self._host_ok():
            return False
        if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            return False
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlparse(origin).netloc.lower() != (self.headers.get("Host") or "").lower():
            return False
        return True

    def _user(self):
        """(uid, запись) вошедшего человека; локально вход не нужен."""
        if not PUBLIC:
            return "local", {"name": "local", "enabled": True, "limit": 0, "images": True,
                             "day": _today(), "used": 0, "imgs": 0, "seen": _now()}
        value = ""
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "session":
                value = v
        return user_from_cookie(value)

    def _send(self, code, body, ctype, extra=None):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _text(self, code, msg):
        self._send(code, msg.encode("utf-8"), "text/plain; charset=utf-8")

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _login_page(self, err="", name=""):
        page = LOGIN_HTML.replace("__ERR__", html.escape(err)).replace("__NAME__", html.escape(name, quote=True))
        self._send(200, page.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": LOGIN_CSP})

    def _read_body(self, limit):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n <= 0:
            return None
        if n > limit:
            if n <= 60_000_000:  # вычитываем и выбрасываем, чтобы браузер получил внятный ответ 413
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    left -= len(chunk)
            return None
        return self.rfile.read(n)

    def _login(self):
        if not PUBLIC:
            return self._send(303, b"", "text/plain", {"Location": "/"})
        if not self._local_request():
            return self._text(403, "Forbidden")
        now = time.time()
        _fails[:] = [x for x in _fails if now - x < 300]
        if len(_fails) >= 10:
            return self._text(429, "Слишком много попыток. Подождите 5 минут.")
        raw = self._read_body(4000)
        if raw is None:
            return self._text(400, "Неверный запрос")
        form = urllib.parse.parse_qs(raw.decode("utf-8", "replace"))
        name = " ".join(form.get("name", [""])[0].split())[:40]
        code = form.get("code", [""])[0].strip()
        if not name:
            return self._login_page("Введите имя", name)
        ok = hmac.compare_digest(code.encode("utf-8"), ACCESS_CODE.encode("utf-8")) or consume_code(code)
        if not ok:
            _fails.append(now)
            time.sleep(1)
            return self._login_page("Неверный код", name)
        with _state_lock:
            too_many = len(STATE["users"]) >= MAX_USERS
        if too_many:
            return self._login_page("Достигнут лимит пользователей. Напишите администратору.", name)
        uid = new_user(name)
        threading.Thread(target=notify_login, args=(uid,), daemon=True).start()
        cookie = f"session={make_cookie(uid)}; Path=/; HttpOnly; SameSite=Strict; Secure; Max-Age=2592000"
        self._send(303, b"", "text/plain", {"Location": "/", "Set-Cookie": cookie})

    def _telegram(self):
        if not TG_TOKEN:
            return self._text(404, "Not found")
        path_ok = hmac.compare_digest(self.path.encode("utf-8", "replace"), f"/telegram/{TG_SECRET}".encode())
        head_ok = hmac.compare_digest((self.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").encode("utf-8", "replace"),
                                      TG_SECRET.encode())
        if not (path_ok and head_ok):
            return self._text(403, "Forbidden")
        raw = self._read_body(MAX_BODY)
        try:
            upd = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            upd = None
        self._send(200, b"ok", "text/plain")
        if isinstance(upd, dict):
            threading.Thread(target=handle_update, args=(upd,), daemon=True).start()

    def do_POST(self):
        if self.path.startswith("/telegram/"):
            return self._telegram()
        if self.path == "/login":
            return self._login()
        if self.path != "/api/chat":
            return self._text(404, "Not found")
        if not self._local_request():
            return self._text(403, "Forbidden")
        uid, u = self._user()
        if not u:
            return self._json(401, {"reply": "Нужен вход. Обновите страницу."})
        if not u["enabled"]:
            return self._json(403, {"reply": "⛔ Доступ отключён администратором."})
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return self._text(415, "Нужен Content-Type: application/json")
        raw = self._read_body(MAX_CHAT_BODY)
        if raw is None:
            return self._text(413, "Слишком большой запрос: прикрепите меньше или файлы поменьше")
        try:
            data = json.loads(raw.decode("utf-8"))
            msgs = data.get("messages") if isinstance(data, dict) else None
            if not isinstance(msgs, list):
                raise ValueError("ожидался список messages")
            atts = data.get("attachments")
            if not isinstance(atts, list):
                atts = None
        except Exception as e:
            return self._json(200, {"reply": f"Ошибка запроса: {e}"})
        limit_msg = use_message(u)
        if limit_msg:
            return self._json(200, {"reply": limit_msg})
        try:
            reply = answer(msgs, atts)
        except Exception as e:
            reply = f"Ошибка сервера: {e}"
        self._json(200, reply if isinstance(reply, dict) else {"reply": str(reply)})

    def do_GET(self):
        u_ = urllib.parse.urlparse(self.path)
        if u_.path == "/api/image":
            if not self._local_request():
                return self._text(403, "Forbidden")
            uid, u = self._user()
            if not u:
                return self._text(401, "Нужен вход")
            if not u["enabled"]:
                return self._text(403, "Доступ отключён администратором")
            if not u["images"]:
                return self._text(403, "Администратор отключил вам картинки")
            q = urllib.parse.parse_qs(u_.query)
            prompt = q.get("p", [""])[0].strip()[:500]
            try:
                seed = int(q.get("s", ["0"])[0]) % 4294967296
            except ValueError:
                seed = 0
            if not prompt:
                return self._text(400, "Пустое описание картинки")
            limit_msg = use_image(u)
            if limit_msg:
                return self._text(429, limit_msg)
            try:
                data, ctype = gen_image(prompt, seed)
            except Exception as e:
                return self._text(502, str(e))
            return self._send(200, data, ctype)
        if u_.path in ("/", "/index.html"):
            # Саму страницу можно открывать откуда угодно; строгая проверка нужна только для API.
            if not self._host_ok():
                return self._text(403, "Forbidden")
            uid, u = self._user()
            if not u:
                return self._login_page()
            if not u["enabled"]:
                return self._send(200, BLOCKED_HTML.encode("utf-8"), "text/html; charset=utf-8",
                                  {"Content-Security-Policy": LOGIN_CSP})
            with _state_lock:
                u["seen"] = _now()
                touch()
            return self._send(200, HTML.encode("utf-8"), "text/html; charset=utf-8",
                              {"Content-Security-Policy": CSP})
        if u_.path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        self._text(404, "Not found")

    def log_message(self, format, *args):
        pass


def main():
    if PUBLIC and len(ACCESS_CODE) < 6:
        raise SystemExit("Задайте переменную окружения ACCESS_CODE (не короче 6 символов): "
                         "без кода публичный сервер не запускается.")
    server = None
    for port in ([PORT] if PUBLIC else range(PORT, PORT + 10)):  # локально: если 8080 занят — следующие
        try:
            server = ThreadingHTTPServer((HOST, port), Handler)
            break
        except OSError:
            continue
    if server is None:
        print(f"Не удалось занять порты {PORT}-{PORT + 9}. Остановите прежний запуск и повторите.")
        return
    url = f"http://{HOST}:{server.server_address[1]}"
    chat = "Groq" if GROQ_API_KEY else "Claude" if ANTHROPIC_API_KEY else "нет ключа"
    imgs = "да" if (CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN) else "нет ключа"
    print(f"ChatGPT Purple запущен: {url}")
    print(f"Чат: {chat} | картинки: {imgs}")
    if PUBLIC:
        store = "Upstash" if (UPSTASH_URL and UPSTASH_TOKEN) else "память (сбросится при перезапуске)"
        print(f"Telegram-бот: {'да' if TG_TOKEN else 'нет'} | админ: {'да' if ADMIN_ID else 'нет'} | хранилище: {store}")
        load_state()
        threading.Thread(target=_flusher, daemon=True).start()
        threading.Thread(target=setup_telegram, daemon=True).start()

        def _stop(*_):
            save_state()
            os._exit(0)
        try:
            signal.signal(signal.SIGTERM, _stop)
        except (ValueError, OSError, AttributeError):
            pass
    else:
        print("Остановить сервер: кнопка Stop в Pydroid 3.")
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if PUBLIC:
            save_state()
        server.server_close()


if __name__ == "__main__":
    main()
