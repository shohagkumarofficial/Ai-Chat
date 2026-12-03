# AI Provider Chat Bot

যেকোনো AI প্রোভাইডারের Base URL + API Key দিয়ে টেলিগ্রামেই চ্যাট। কমান্ড লাগে না, সবকিছু রঙিন বাটনে।

## ফিচার
- ➕ তৈরি প্রোভাইডার (OpenAI, Anthropic, Gemini, OpenRouter, Groq, DeepSeek, Together, Mistral, xAI) বা 🛠 কাস্টম (Base URL + Key)
- টাইপ: OpenAI-compatible / Anthropic / Gemini
- 🧠 মডেল অটো-ফ্যাচ (পেজিনেশনসহ), ✍️ ম্যানুয়াল মডেল নাম, 🔄 রিফ্রেশ
- একাধিক প্রোভাইডার, সুইচ/মুছে ফেলা
- স্ট্রিমিং উত্তর, প্রতি ইউজারের আলাদা হিস্ট্রি
- 🔒 API Key Fernet দিয়ে এনক্রিপ্ট, পাঠানোর পর মেসেজ অটো-ডিলিট
- 🛡 SSRF সুরক্ষা: শুধু https, প্রাইভেট/লোকাল IP ব্লক, রিডাইরেক্ট বন্ধ

## চালানো (VPS)
```bash
git clone <repo> && cd ai-provider-chat-bot
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # BOT_TOKEN বসান
python -m app
```

### systemd (ব্যাকগ্রাউন্ডে চালু রাখতে)
`/etc/systemd/system/aibot.service`
```ini
[Unit]
Description=AI Provider Chat Bot
After=network-online.target

[Service]
WorkingDirectory=/root/ai-provider-chat-bot
ExecStart=/root/ai-provider-chat-bot/.venv/bin/python -m app
Restart=always

[Install]
WantedBy=multi-user.target
```
`systemctl enable --now aibot`

## টেস্ট
```bash
pip install pytest && pytest -q
```

## নোট
- `data/` ফোল্ডার (ডাটাবেস + `.secret.key`) ব্যাকআপ রাখুন। Key হারালে সেভ করা API Key পড়া যাবে না।
- রঙিন বাটন টেলিগ্রামের নতুন ভার্সনে দেখা যায়; পুরোনো অ্যাপে ইমোজি রঙ দেখায়।
- `ALLOWED_USER_IDS` দিয়ে বটকে প্রাইভেট রাখা যায়।
