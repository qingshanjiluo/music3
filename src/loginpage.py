# -*- coding: utf-8 -*-
"""登录页（独立最小 HTML，与主站同色系：米白底 + 朱红主色）。"""
from __future__ import annotations

import html

_CSS = """
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
  font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC","Source Han Sans SC","Segoe UI",system-ui,sans-serif;
  background:#faf9f6;color:#1c1a17}
.card{width:380px;max-width:92vw;background:#fff;border:1px solid #e6e3dc;border-radius:14px;
  padding:30px 28px 26px;box-shadow:0 14px 44px rgba(0,0,0,.08)}
.brand{display:flex;align-items:center;gap:10px;margin-bottom:22px}
.dot{width:34px;height:34px;border-radius:9px;background:#c4381f;display:flex;align-items:center;
  justify-content:center;color:#fff;font-size:17px;font-weight:700}
.brand b{font-size:17px;letter-spacing:.2px}
.brand span{display:block;font-size:11px;color:#7a736b;margin-top:1px}
label{display:block;font-size:12px;color:#7a736b;margin:14px 0 6px}
input{width:100%;padding:10px 12px;border:1px solid #e6e3dc;border-radius:9px;font-size:13.5px;
  background:#fdfcfa;color:#1c1a17;outline:none;transition:.15s;
  font-family:inherit}
input:focus{border-color:#c4381f;background:#fff;box-shadow:0 0 0 3px rgba(196,56,31,.08)}
button{width:100%;margin-top:20px;padding:11px;border:0;border-radius:9px;background:#c4381f;
  color:#fff;font-size:14px;font-weight:600;cursor:pointer;transition:.15s;font-family:inherit}
button:hover{background:#a92e19}
button:disabled{opacity:.6;cursor:not-allowed}
.err{margin-top:14px;padding:9px 11px;border-radius:8px;background:#fdecea;border:1px solid #f5c6c0;
  color:#a92e19;font-size:12.5px;display:none}
.err.on{display:block}
.foot{margin-top:18px;font-size:11px;color:#a39c93;text-align:center;line-height:1.6}
"""

_PAGE = """<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>登录 · music3</title>
<style>%s</style>
</head><body>
<form class="card" id="f" autocomplete="on">
  <div class="brand">
    <div class="dot">♪</div>
    <div><b>music3</b><span>B站 / 网易云 / QQ音乐</span></div>
  </div>
  <label for="email">管理员邮箱</label>
  <input id="email" name="email" type="email" autocomplete="username" required value="%s">
  <label for="pw">口令</label>
  <input id="pw" name="password" type="password" autocomplete="current-password" required>
  <div class="err" id="err"></div>
  <button type="submit" id="go">登录</button>
  <div class="foot">仅限授权管理员访问<br>登录态保留 7 天</div>
</form>
<script>
const f=document.getElementById('f'), err=document.getElementById('err'), go=document.getElementById('go');
f.onsubmit=async (ev)=>{
  ev.preventDefault();
  err.classList.remove('on'); go.disabled=true; go.textContent='登录中…';
  try{
    const r = await fetch('/api/login', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({email: document.getElementById('email').value.trim(),
                            password: document.getElementById('pw').value})
    });
    const d = await r.json().catch(()=>({}));
    if(r.ok && d.ok){ location.replace('/'); return; }
    err.textContent = d.error || '账号或口令不正确';
    err.classList.add('on');
  }catch(e){
    err.textContent='网络错误：'+e; err.classList.add('on');
  }
  go.disabled=false; go.textContent='登录';
};
</script>
</body></html>"""


def html_page(err="", email=""):
    return _PAGE % (_CSS, html.escape(email or "", quote=True))