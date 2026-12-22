# Web app — သုံးနည်း နဲ့ server တင်နည်း

## ဘယ်လို အလုပ်လုပ်လဲ

1. Client က ဖုန်းနဲ့ ဝင်၊ clip တွေ upload လုပ် → **"Editor ကို စောင့်နေတယ်"**
2. ပိုင်ရှင် (ခင်ဗျား) က ကိုယ့် Claude Code ထဲမှာ ပြော: **"စောင့်နေတဲ့ job တွေ လုပ်ပေး"**
3. Claude က clip တွေကို ကြည့်၊ style ရွေး၊ render၊ ပြန်စစ်၊ publish (`.claude/skills/tattoo-editor/SKILL.md`)
4. Client ဆီမှာ video ပေါ်လာ → download (music ပါ / မပါ)

"တခြား style နဲ့ ထပ်လုပ်မယ်" ခလုတ်က AI မသုံးဘူး။ Claude ရွေးထားပြီးသား shot တွေကို rule နဲ့ ပြန် render တာမို့ အလိုအလျောက် ထွက်တယ်။

**Client upload လုပ်တာနဲ့ Claude ကို အလိုအလျောက် နှိုးတဲ့ script / cron / webhook မထည့်ပါနဲ့။** Subscription က ပိုင်ရှင် ကိုယ်တိုင် သုံးဖို့ ဖြစ်လို့ ခိုင်းတာက ပိုင်ရှင် ဖြစ်ရမယ်။ အလိုအလျောက် လိုချင်ရင် `TATTOO_ENGINE=gemini` (API key, video တစ်ပုဒ် ~$0.04) သုံးပါ။

## Server တင်နည်း (Ubuntu VPS, 4 vCPU / 8 GB)

```bash
sudo apt install -y ffmpeg python3-venv git
git clone <repo> && cd OpenHandsTesting/prototype
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
bash fetch_assets.sh && python3 analyze_music.py

python3 -m app.users add owner --admin      # password ပြပေးမယ်
python3 -m app.users add client1 --limit 30 # client တစ်ယောက်ချင်းစီ
TATTOO_HTTPS=1 uvicorn app.server:app --host 127.0.0.1 --port 8000
```

- Internet ကို မဖွင့်ခင် HTTPS လိုတယ်။ Caddy ဆိုရင် `Caddyfile` မှာ:
  `reels.example.com { reverse_proxy 127.0.0.1:8000 }`
- `uvicorn` ကို process တစ်ခုတည်း run ပါ (`--workers` မသုံးနဲ့၊ render တန်းစီတာက process ထဲမှာ ရှိတယ်)။
- အဲ့ server ပေါ်မှာပဲ Claude Code ထည့်၊ ကိုယ့် account နဲ့ login ဝင်၊ repo folder ထဲမှာ ဖွင့်ပါ။
- `prototype/data/` ထဲမှာ client video နဲ့ login တွေ ရှိတယ်။ Git ထဲ မဝင်ဘူး၊ backup ကိုယ်တိုင် လုပ်ပါ။

## Setting

| Env | အဓိပ္ပာယ် |
|---|---|
| `TATTOO_ENGINE` | `editor` (default, ပိုင်ရှင်က Claude ကို ခိုင်း) / `gemini` (အလိုအလျောက်, `OPENROUTER_API_KEY` လို) / `demo` (စမ်းဖို့) |
| `TATTOO_DATA` | data folder (default `prototype/data`) |
| `TATTOO_HTTPS=1` | cookie ကို HTTPS မှာပဲ ပို့ |
