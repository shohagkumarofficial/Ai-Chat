# Ai-Chat

নিজের API দিয়ে চ্যাট করার ওয়েব অ্যাপ: OpenAI, Anthropic (Claude), Google Gemini এবং যেকোনো OpenAI-compatible Base URL (OpenRouter, Groq, Ollama ইত্যাদি)।

- Zero-dependency Node.js সার্ভার (`server.js`): স্ট্যাটিক ফাইল + স্ট্রিমিং প্রক্সি (`/api/chat`, `/api/models`)।
- API key ও চ্যাট হিস্ট্রি শুধু ব্রাউজারের localStorage-এ থাকে; সার্ভার কিছু সংরক্ষণ করে না।
- প্রক্সিতে SSRF সুরক্ষা আছে (প্রাইভেট/লোকাল IP ব্লক; লোকাল টেস্টে `ALLOW_PRIVATE=1`)।

## চালানো

```
npm start   # http://localhost:3000
npm test
```

## my.domcloud.co-তে ডিপ্লয়

1. my.domcloud.co-তে ওয়েবসাইট তৈরি করুন, Deploy অংশে `.domcloud.yml`-এর কনফিগ পেস্ট করে Deploy চাপুন।
2. Passenger `server.js` চালাবে; `public/` nginx-এর root।
