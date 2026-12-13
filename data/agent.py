import os
import pandas as pd
import requests

# 1. Load CSV data (period, number, size)
df = pd.read_csv("data/results.csv", dtype={"period": str, "number": str, "size": str})
df["number"] = df["number"].str.strip()
df["size"] = df["size"].str.strip().str.upper()

# 2. Analyze Number frequency & Big/Small (B/S) ratio
num_freq = df["number"].value_counts()
hot_numbers = num_freq.head(3).to_dict()
cold_numbers = num_freq.tail(3).to_dict()

size_freq = df["size"].value_counts().to_dict()
recent_10 = df.tail(10)[["period", "number", "size"]].to_dict(orient="records")

prompt = f"""
သင်သည် WinGo / Lottery Data Analysis AI Agent ဖြစ်သည်။
အောက်ပါ historical data များကို ခွဲခြမ်းစိတ်ဖြာပြီး နောက်တစ်ကြိမ်အတွက် ဖြစ်နိုင်ခြေအများဆုံး Size (B သို့မဟုတ် S) နှင့် ဂဏန်း (၂) ခုကို အကြောင်းပြချက်တိုတိုနှင့်အတူ အကြံပြုပေးပါ။

- စုစုပေါင်း Record အရေအတွက်: {len(df)}
- Big / Small (B/S) စုစုပေါင်း အရေအတွက်: {size_freq}
- အထွက်အများဆုံး ဂဏန်းများ (Hot): {hot_numbers}
- အထွက်အနည်းဆုံး ဂဏန်းများ (Cold): {cold_numbers}
- နောက်ဆုံး (၁၀) ကြိမ် မှတ်တမ်း: {recent_10}

မှတ်ချက်: ဤခန့်မှန်းချက်သည် ယခင်ဒေတာများပေါ် အခြေခံ၍ ဖြစ်နိုင်ခြေကိုသာ တွက်ချက်ခြင်းဖြစ်ပြီး ၁၀၀% အာမမခံနိုင်ကြောင်း သတိပေးချက် တစ်ကြောင်း ထည့်ပေးပါ။
"""

# 3. Call Gemini API
api_key = os.environ.get("GEMINI_API_KEY", "").strip()
url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"

payload = {
    "contents": [{"parts": [{"text": prompt}]}]
}

res = requests.post(url, json=payload, timeout=30)
data = res.json()

try:
    ai_output = data["candidates"][0]["content"]["parts"][0]["text"]
except Exception:
    ai_output = f"Gemini API Error: {data}"

header = f"📊 *AI Agent Auto Analysis ({len(df)} rounds)*\n\n"
final_message = header + ai_output

print(final_message)

# 4. Send report to Telegram (Personal or Group Chat ID)
tg_token = os.environ.get("TG_BOT_TOKEN", "").strip()
tg_chat_id = os.environ.get("TG_CHAT_ID", "").strip()

if tg_token and tg_chat_id:
    tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
    tg_payload = {
        "chat_id": tg_chat_id,
        "text": final_message[:4000],
        "parse_mode": "Markdown"
    }
    tg_res = requests.post(tg_url, json=tg_payload, timeout=20)
    if tg_res.status_code != 200:
        # Markdown parse error ဖြစ်ပါက plain text အဖြစ် ပြန်ပို့မည်
        requests.post(tg_url, json={"chat_id": tg_chat_id, "text": final_message[:4000]}, timeout=20)
  
