# Dars boti: test tekshiruvchi (1-bosqich)

O‘quvchi Telegram ichida ochiladigan titulni belgilab yuboradi, bot tekshiradi, muddat tugagach ustozga umumiy o‘zlashtirish, topshirmaganlar va har kimning zaif mavzularini yuboradi.

## O‘rnatish
1. `@BotFather` da `/newbot` bilan yangi bot oching (boshqa botning tokeni to‘g‘ri kelmaydi).
2. Serverda: `curl -fsSL https://raw.githubusercontent.com/crmprospect/dars-bot/main/install.sh | bash`

Token faqat serverdagi `.env` da turadi. Baza `~/dars-bot/data/` da, o‘chirilmasin.

## Ustoz uchun
1. **👥 Guruhlar**: guruh oching, o‘quvchilar ro‘yxatini kiriting, havolani guruhga tashlang.
2. **➕ Yangi test**: nom, savollar tuzilishi, kalit, mavzular.
3. **📝 Testlar** → test → guruh: «Muddatsiz ochish» (oldindan yechish uchun). Dars o‘tgach «Ertaga 23:59» yoki boshqa sana.
4. Muddat tugaganda yoki hamma topshirganda hisobot (rasm va matn) o‘zi keladi, guruhga yo‘naltirasiz.

## Qoidalar
- Har o‘quvchi testni bir marta topshiradi. Ballni darhol ko‘radi, xatolarini test yakunlangach.
- To‘g‘ri javoblar test ochilgan barcha guruhlarda yakunlangandan keyingina ko‘rsatiladi.
- Bir darsning 1- va 2-darajasi bir xil nom bilan kiritiladi, har birining tituli alohida. Muddat ikkalasiga umumiy. O‘quvchining darajasini ustoz «Guruhlar → 🎚 Darajalar»da belgilaydi (standart: 1), unga faqat o‘sha titul ochiladi. Hisobot har daraja uchun alohida.
- Tayyor testni `.json` fayl qilib botga yuborsa bo‘ladi: `{"title", "level", "types": "4*32,6*3,w*8,p*1", "keys": [...], "topics": [[1, 10, "Fonetika"]]}` yoki shularning ro‘yxati.
- `p`: a va b qismli yozma savol, kalitda ikki qator, har qismi yarim ball. Yozma kalitda variantlar `/` bilan ajratiladi. Kalitda vergul bo‘lsa («doʻst, dushman»), so‘zlar tartibi ahamiyatsiz.
- Mavzu natijasi 60% dan past bo‘lsa, kamchilik hisoblanadi (`WEAK`, `bot/grading.py`).
- Kalit tuzatilsa, natijalar yangi kalit bilan qayta hisoblanadi.

## Tuzilishi
`docs/` titul va ustoz sahifasi (Render static site, serversiz: https://dars-bot-titul.onrender.com), `bot/` aiogram boti. Sahifa javobni `Telegram.WebApp.sendData` orqali botga xabar qilib yuboradi, shuning uchun serverda domen va ochiq port kerak emas. Titul faqat klaviaturadagi tugmadan ochilganda ishlaydi. Sahifa o‘zgarsa, `bot/app.py` dagi `WEB_VERSION` ni oshiring.

Sinov: `pip install -r requirements.txt pytest && python -m pytest -q`
