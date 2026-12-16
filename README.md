# 🤖 Personal Assistant Agent

မြန်မာလို chat လုပ်ပြီး နေ့စဉ်အလုပ်တွေကို ခိုင်းလို့ရတဲ့ AI agent web app ပါ။
AI model ကို [OpenRouter](https://openrouter.ai) ကနေ ခေါ်သုံးပါတယ်။

## လုပ်ပေးနိုင်တာတွေ
| | ဥပမာ |
|---|---|
| ✅ Todo | "မနက်ဖြန် ၉ နာရီ ဆရာဝန်ဆီသွားဖို့ မှတ်ထား" · "ဘာတွေ လုပ်စရာ ကျန်သေးလဲ" |
| 📝 မှတ်စု | "wifi password က abc123 လို့ မှတ်ထား" · "wifi password ဘာလဲ" |
| 💰 ငွေစာရင်း | "ထမင်းဖိုး ၅၀၀၀ ကျတယ်" · "ဒီလ ဘာတွေမှာ အများဆုံး သုံးလဲ" |
| 🔍 Web ရှာ | "ဒီနေ့ ရွှေဈေး ရှာပေး" · "ဒီ link ကို အကျဉ်းချုပ်ပေး" |
| 📧 Gmail | "မဖတ်ရသေးတဲ့ email တွေ အကျဉ်းချုပ်ပေး" · "Ko Aung ကို reply draft ရေးပေး" |
| 📅 Calendar | "ဒီအပတ် ဘာ meeting တွေ ရှိလဲ" · "သောကြာ ၂ နာရီ meeting ထည့်ပေး" |

ညာဘက် dashboard မှာ Todo၊ ဒီလ ငွေစာရင်းနဲ့ မှတ်စုတွေကို ကြည့်လို့ရပါတယ်။
Email ကို draft အရင်ရေးပြီး ခင်ဗျား "ပို့" လို့ ပြောမှ ပို့ပါတယ်။

## Run နည်း

Python 3.10 နဲ့ အထက် လိုပါတယ်။

```bash
cd assistant
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # ပြီးရင် .env ထဲမှာ OPENROUTER_API_KEY ထည့်ပါ
uvicorn app.main:app --reload
```

Browser မှာ http://localhost:8000 ကို ဖွင့်ပါ။

Data တွေက `assistant/data/assistant.db` (SQLite) ထဲမှာ သိမ်းပါတယ်။

## Gmail / Calendar ချိတ်နည်း (မချိတ်လည်း ကျန်တာတွေ သုံးလို့ရ)

1. https://console.cloud.google.com မှာ project တစ်ခု ဆောက်ပါ။
2. **APIs & Services → Library** ထဲမှာ **Gmail API** နဲ့ **Google Calendar API** ကို Enable လုပ်ပါ။
3. **OAuth consent screen** ကို External အဖြစ် ဖြည့်ပါ။ **Test users** ထဲမှာ ကိုယ့် Gmail ကို ထည့်ပါ။
4. **Credentials → Create credentials → OAuth client ID** ကို နှိပ်ပြီး type ကို **Web application** ရွေးပါ။
   **Authorized redirect URI** နေရာမှာ `http://localhost:8000/auth/google/callback` ထည့်ပါ။
5. JSON ကို download လုပ်ပြီး `assistant/google_client_secret.json` အဖြစ် သိမ်းပါ။
6. App ထဲက **Google ချိတ်ရန်** ခလုတ်ကို နှိပ်ပါ။

## Code ဖွဲ့စည်းပုံ

```
assistant/
  app/
    main.py        web server (chat API, dashboard API, Google login)
    agent.py       agent loop: model ကိုမေး → tool run → ပြန်မေး
    config.py      .env settings
    db.py          SQLite
    tools/         agent သုံးတဲ့ tool များ (notes, finance, web, google)
  static/          chat UI (HTML/CSS/JS)
```

Tool အသစ်ထည့်ချင်ရင် `tools/` ထဲမှာ function တစ်ခုရေးပြီး `@tool(...)` တပ်ရုံပါပဲ။
