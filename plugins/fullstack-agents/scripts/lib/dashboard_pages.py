"""Small server-rendered screens available before the dashboard bundle is authorized."""
from html import escape

STYLE = """
*{box-sizing:border-box}body{margin:0;display:grid;place-items:center;min-height:100svh;
background:#eef1ed;color:#192f2b;font:16px/1.5 system-ui,sans-serif;padding:20px}
main{width:min(100%,420px);background:white;padding:clamp(24px,5vw,40px);border:1px solid #d5ddd7;
border-radius:16px;box-shadow:0 14px 46px #1737280d}
header{display:flex;align-items:center;gap:10px;font-weight:650;color:#246451}
b{background:#17614e;color:white;padding:4px 9px;border-radius:7px;font:700 18px monospace}
h1{font-size:26px;letter-spacing:-.03em;margin:24px 0 12px}
label{display:block;font-weight:550;font-size:14px;margin-top:16px}
input,button{font:inherit;width:100%;padding:11px;border-radius:7px;border:1px solid #9badab;margin-top:6px}
input:focus-visible,button:focus-visible{outline:3px solid #64c2ad;outline-offset:2px}
button{cursor:pointer;background:#17614e;color:white;border:0;font-weight:600;margin-top:24px}
button:hover{background:#104837}p{color:#536664;font-size:14px}
footer{display:flex;align-items:baseline;justify-content:space-between;margin-top:14px}
footer button,a{font-size:14px;color:#17614e;background:none;padding:0;margin:0}
footer button:hover{background:none;text-decoration:underline}[role=alert]{color:#a02716}
"""


def page(name="", forced=False, error="", bootstrap=False, token=False):
    title = "Set a new password" if forced else "Change password" if name else "Sign in"
    content = f'<p role="alert">{escape(error)}</p>' if error else ""
    if token:
        title = "Administrator access"
        content = "<p>Signed in with an administrator token. Log out to use a password account.</p><form method=post action=/api/logout><button>Logout</button></form>"
    else:
        if name:
            content += f"<p>Signed in as <strong>{escape(name)}</strong>. Use at least 12 characters. Avoid common passwords and your username.</p>"
        if bootstrap and not name:
            content += "<p role=alert>Warning: the default administrator password is still active. Change it immediately.</p>"
        action = "change-password" if name else "login"
        content += f'<form method="post" action="/api/{action}">'
        if not name:
            content += '<label>Username<input name="username" autocomplete="username" required autofocus></label>'
        label = "Current password" if name else "Password"
        content += f'<label>{label}<input type="password" name="password" autocomplete="current-password" required></label>'
        if name:
            for key, label in (("new", "New password"), ("confirm", "Confirm new password")):
                content += f'<label>{label}<input type="password" name="{key}" autocomplete="new-password" minlength="12" required></label>'
        submit = "Save password" if name else "Sign in"
        content += f"<button>{submit}</button></form>"
        if name:
            back = "" if forced else '<a href="/">Back to dashboard</a>'
            content += f'<footer>{back}<form method="post" action="/api/logout"><button>Logout</button></form></footer>'
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · Agents</title>
<style>{STYLE}</style><main><header><b>&gt;_</b> Agents dashboard</header>
<h1>{title}</h1>{content}</main></html>""".encode()


def users_page(users, link, temporary=None, error=""):
    rows = []
    for name, user in sorted(users.items()):
        state = "Disabled" if user.get("disabled") else "Password change required" if user["must_change_password"] else "Active"
        reset = "Enable and reset" if user.get("disabled") else "Reset password"
        rows.append(f"""<form method="post" action="/api/users">
        <input type="hidden" name="name" value="{escape(name)}">
        <strong>{escape(name)}</strong> · {user['role'].title()} · {state}
        <div><button name="action" value="reset">{reset}</button>
        <button name="action" value="disable">Disable</button>
        <button name="action" value="remove">Remove</button></div></form>""")
    notice = f'<p role="alert">{escape(error)}</p>' if error else ""
    if temporary:
        notice = f'<p>Temporary password · shown once</p><code>{escape(temporary)}</code>'
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Users · Agents</title>
<style>{STYLE}main{{width:min(100%,640px)}}form{{padding:16px 0;border-bottom:1px solid #ddd}}
div{{display:flex;gap:8px;flex-wrap:wrap}}button,select{{width:auto;margin-top:12px;font-size:14px}}
code{{background:#e4f5ee;padding:6px}}main{{overflow-wrap:anywhere}}</style>
<main><a href="/">Back to dashboard</a><h1>Users</h1>
<p>Share this sign-in link with teammates</p><strong>{escape(link)}</strong>{notice}
<form method="post" action="/api/users"><label>Username<input name="name" required maxlength="64"
pattern="[a-zA-Z0-9_.\\-]+"></label>
<label>Role <select name="role"><option value="limited">Limited</option><option value="admin">Admin</option></select></label>
<button name="action" value="add">Create user</button></form>
{''.join(rows)}</main></html>""".encode()
