# Dars boti: test tekshiruvchi (1-bosqich)

O‘quvchi Telegram ichida ochiladigan titulni belgilab yuboradi, bot tekshiradi, muddat tugagach ustozga umumiy o‘zlashtirish, topshirmaganlar va har kimning zaif mavzularini yuboradi.

## O‘rnatish
1. `@BotFather` da `/newbot` bilan yangi bot oching (boshqa botning tokeni to‘g‘ri kelmaydi).
2. Serverda: `curl -fsSL https://raw.githubusercontent.com/crmprospect/dars-bot/main/install.sh | bash`

Token faqat serverdagi `.env` da turadi. Baza `~/dars-bot/data/` da, o‘chirilmasin.

## Ustoz uchun
1. Bir marta `/kalit ...` xabarini botga yuborasiz: `testlar/` dagi tayyor testlar yuklanadi, guruh bo‘lmasa bittasi o‘zi yaratiladi. Testlar hali hech kimga ko‘rinmaydi.
2. O‘quvchi botga start bosib, bir marta telefon raqamini yuboradi, ism-familiyasini yozadi va guruhini tanlaydi (guruh bitta bo‘lsa yoki guruh havolasi bilan kirsa, tanlash so‘ralmaydi). Guruhni keyin faqat ustoz o‘zgartiradi: Guruhlar → O‘quvchilar → ism → «🔀 Boshqa guruhga o‘tkazish».
3. **Dars testlari** doim ochiq va muddatsiz: o‘quvchi 81% olsa, keyingi dars testi o‘zi chiqadi, 1- va 2-daraja alohida navbat. Kim qaysi darsda: **👥 Guruhlar** → guruh → «📝 Shu guruh testlari va natijalari» → «📘 Dars testlari natijalari». «📣 O‘quvchilarga testlarini yuborish» (Testlar → Dars testlari) hammaga hozirgi testlari va yangi tugmalarini yuboradi.
4. **📖 Matnlar** (ilmiy va badiiy) ham doim ochiq, har turi alohida navbatda. Matn va 5 ta savol botning o‘zida chiqadi, o‘quvchi javobni tugmalar bilan belgilaydi; kamida 4 tasi to‘g‘ri bo‘lsa, keyingi matn ochiladi, aks holda 1 soatdan keyin qayta ishlaydi. Matnlar `.json` fayl qilib botga yuboriladi, xuddi shu nomli matn bo‘lsa yangilanadi. Repoga qo‘yilmaydi. Natijalar: guruh → «📝 Shu guruh testlari» → «📖 Matnlar natijalari».
5. **Milliy sertifikat testi va MS namunasi**ni ustoz ochadi: **📝 Testlar** → bo‘lim → test → muddat → guruh → «🚀 Ochish». Muddat tugagach hisobot (rasm va matn) o‘zi keladi.

Ustozda ham titul tugmalari bor: undan yuborilgan javob tekshiriladi, lekin saqlanmaydi.

**📊 Hisobot** → guruh → davr (7 kun, 30 kun, hammasi): «📈 Guruh statistikasi» ustoz uchun, o‘quvchi ismi bosilsa uning alohida varaqasi keladi, ustoz uni ota-onasiga yo‘naltiradi. Guruhda ham, o‘quvchida ham bitta test bo‘yicha hisobot bor. Havola bilan ulangan ota-onalarga har test natijasi va yakshanba 19:00 da 7 kunlik hisobot o‘zi boradi (guruh → «👨‍👩‍👧 Ota-onalarni ulash»).

## Boshqaruv sahifasi
Ustozning hamma menyusi veb sahifada: `docs/panel.html` (Render), ma’lumotni bot serveridan oladi (`bot/panel.py`). Har so‘rovda Telegram imzosi va admin ekani (`ADMIN_IDS` yoki bazadagi qo‘shimcha adminlar) tekshiriladi, sahifada va repoda hech qanday ma’lumot saqlanmaydi. Serverda bir marta yoqiladi: `bash ~/dars-bot/deploy/panel.sh` (443-port tashqaridan ochiq bo‘lsin; domen kerak emas), o‘chirish: `... panel.sh off`. Yoqilgach, botda «Boshqaruv» tugmasi chiqadi. Botdagi tugmalar avvalgidek ishlaydi.

## O‘quvchining sahifasi
Botga ulangan o‘quvchining chatida «Sahifam» tugmasi turadi (`docs/sahifam.html`, `bot/mypage.py`): navbatdagi testi, darslari, matnlari va natijalari bitta joyda, titul va matnlar ham shu sahifaning o‘zida ochiladi. Boshqaruv sahifasi bilan bitta manzilda ishlaydi: `PANEL_URL` bo‘lmasa, tugma chiqmaydi. O‘quvchi kimligi faqat Telegram imzosidan olinadi, u `my_` amallaridan boshqasini bajara olmaydi, to‘g‘ri javoblar sahifaga yuborilmaydi. Javob chatdagi bilan bitta qoidada tekshiriladi va natijasi chatga ham boradi. Chatdagi tugmalar avvalgidek ishlaydi. Tugma 15 soniyada bir tekshiriladi (`sync`): chiqarilgan o‘quvchidan o‘zi olinadi.

## Yangi dars qo‘shish
Repo ochiq, shuning uchun test kaliti faqat shifrlangan holda qo‘yiladi: `python tools/shifrla.py KALIT_FAYLI dars.json testlar/2-dars.enc`, keyin `main` ga push. `.json` hujjatdan tayyorlanadi. Bot yangilanganda darsni o‘zi yuklaydi va navbati yetgan o‘quvchilarga xabar beradi. Shifr kaliti va `.json` repoga qo‘yilmaydi.

## Qoidalar
- O‘quvchi yuborgan zahoti natija va mavzular bo‘yicha bilim tahlilini oladi. Xato savollarning raqami har natijada shu zahoti aytiladi (81% dan past bo‘lsa ham), to‘g‘ri javoblari aytilmaydi. «Sahifam»da har urinishning xatolari alohida turadi; milliy sertifikat testida raqamlar test hamma guruhda tugagach chiqadi.
- Dars testlari navbati: har darajada 81% olinmagan birinchi dars chiqadi, keyingilari yopiq. Yangi o‘quvchi guruh hozir turgan darsdan o‘zi boshlaydi (`newcomer`, `pace`: oxirgi 30 kunda faol o‘quvchilar navbatining o‘rtasi; guruhning birinchi haftasida 1-dars). Istasa ustoz o‘zgartiradi: bittasiga «Guruhlar → O‘quvchilar → ism → 🚩», guruhga endi qo‘shiladiganlarga guruh sahifasidagi «🚩»; undan oldingi darslar chiqmaydi va talab qilinmaydi. Avval 81% olingan darslar o‘tilgan hisoblanadi (`agenda`, `bot/db.py`).
- Ustoz ochgan testlar bir-birini ham, darslarni ham to‘smaydi. Natija 81% dan past bo‘lsa (`PASS`, `bot/grading.py`), muddat ichida qayta ishlanadi, muddat tugagach yopiladi; ustoz muddatni uzaytirsa, yana ochiladi. Eng yaxshi natija hisobga olinadi.
- Qayta urinishlar orasida kamida 1 soat o‘tadi (`RETRY_WAIT`, `bot/grading.py`): foizga qarab ketma-ket taxmin qilib bo‘lmaydi. Erta yuborilgani urinish hisoblanmaydi, javoblar titulda qoladi.
- «↩️ Ochishni bekor qilish» ustoz ochgan testni guruhdan qaytarib oladi.
- To‘g‘ri javoblar MS namunasida test hamma guruhda yakunlangan va hamma 81% olgandagina, sertifikatda hamma guruh tugatgach ko‘rsatiladi. Dars testlarida ko‘rsatilmaydi: ular boshqalarga ochiq turadi.
- Bir darsning 1- va 2-darajasi bir xil nomli ikkita alohida test. «Guruhlar → 🎚 Darajalar»da daraja belgilangan o‘quvchiga faqat o‘sha daraja chiqadi.
- Har urinishdan keyin mavzular foizi rasm bo‘lib chiqadi (oldingi urinish bilan solishtirib). «📊 Bilim tahlilim» ham rasm: foizlar faqat ishlangan testlardan, ishlanmaganlari alohida qizil.
- Matnli test: `{"title": "1-ilmiy matn", "types": "4*5", "keys": [...], "topics": [[1, 1, "Perifraz"]], "body": {"nom", "muallif", "matn": [["1", "..."]], "jadval": {"sarlavha", "qatorlar"} yoki null, "lugat", "savollar": [["savol", [4 variant]]]}}` yoki shularning ro‘yxati. Nomdagi raqam navbatni, qolgani turini bildiradi: «1-g‘azal» ham bo‘ladi. O‘tish chegarasi `need` (`bot/grading.py`).
- Tayyor testni `.json` fayl qilib botga yuborsa bo‘ladi: `{"title", "level", "types": "4*32,6*3,w*8,p*1", "keys": [...], "topics": [[1, 10, "Fonetika"]]}` yoki shularning ro‘yxati.
- `p`: a va b qismli yozma savol, kalitda ikki qator, har qismi yarim ball. Yozma kalitda variantlar `/` bilan ajratiladi. Kalitda vergul bo‘lsa («doʻst, dushman»), so‘zlar tartibi ahamiyatsiz.
- `m`: moslashtirish savoli, titulda bitta quti ichida 33, 34, 35 (A–F). `m*100` = 100 ta savol, 300 ta javob, har javob bir ball; mavzu oralig‘i savol raqamida (1–100). `6*300` va har uch qatorga «N-savol (33, 34, 35): mavzu» yozilgan fayl o‘zi shunga aylantiriladi.
- Mavzu natijasi 60% dan past bo‘lsa, kamchilik hisoblanadi (`WEAK`, `bot/grading.py`).
- Kalit tuzatilsa, hamma urinish yangi kalit bilan qayta hisoblanadi va eng yaxshisi qayta tanlanadi. Javoblari saqlanmagan eski urinishlar (2026-12-31 gacha) avvalgi foizida qoladi.
- Guruhdan chiqarilgan o‘quvchining natijalari saqlanadi: «↩️ Qaytarish» yoki o‘zi qayta ro‘yxatdan o‘tishi bilan tiklanadi.
- Zaxira: har kuni 03:00 dan keyin bazaning nusxasi `data/zaxira/` ga (14 kunlik) va ustozning Telegramiga yuboriladi; `/zaxira` darrov yuboradi. Tiklash: `touch ~/dars-bot/.pauza` (aks holda kuzatuv botni o‘zi yoqadi, oxirida o‘chiriladi), botni to‘xtatib (`docker compose stop`), `data/dars.db-wal` va `data/dars.db-shm` ni o‘chirib, nusxani `data/dars.db` nomi bilan qo‘ying va botni yoqing.

## Kuzatuv
`deploy/watch.sh` har 3 daqiqada botni tekshiradi: to‘xtagan yoki qotib qolgan bo‘lsa (`data/alive` belgisi: bot tirikligi va Telegramdan oxirgi yangilik vaqti), `dars-bot` ni qayta yoqadi va bosh adminga yozadi; yordam bermasa, 30 daqiqada bir urinadi va 6 soatda bir aytadi. Holati `~/.dars-watch/` da. Butun server o‘chsa, faqat yonganidan keyin aytadi.

## Tuzilishi
`bot/progress.py` hisobot bo‘limi, `bot/parents.py` ota-onalar (bir kishilik havola, har test natijasi, yakshanba 19:00 da 7 kunlik hisobot), `bot/matn.py` matnli testlar (`docs/matn.html` sahifasida ochiladi: matn `docs/m/` da shifrlangan, kaliti faqat bot tugmasida, javobni bot tekshiradi; `tools/matn_sahifa.py` tayyorlaydi), `docs/` titul va ustoz sahifasi (Render static site, serversiz: https://dars-bot-titul.onrender.com), `bot/` aiogram boti. Sahifa javobni `Telegram.WebApp.sendData` orqali botga xabar qilib yuboradi, shuning uchun serverda domen va ochiq port kerak emas. Titul faqat klaviaturadagi tugmadan ochilganda ishlaydi. Sahifa o‘zgarsa, `bot/app.py` dagi `WEB_VERSION` ni oshiring.

Sinov: `pip install -r requirements.txt pytest && python -m pytest -q`

## Milliy sertifikat testi
- «➕ Yangi test»da turi «Milliy sertifikat testi» qilib tanlanadi: 1–32 A–D, 33–35 A–F, 36–39 bitta yozma javob, 40–44 a va b javob (49 ta javob). Esse kirmaydi.
- Hamma guruhga birdan ochiladi, bir marta topshiriladi, 81% qoidasi va qayta ishlash qo‘llanmaydi.
- Oxirgi guruh tugagach hamma qatnashchi birga Rasch modelida, JMLE usulida hisoblanadi (`bot/rasch.py`): T = 50 + 10·(θ − o‘rtacha)/standart og‘ish, 0–75. A+ 70, A 65, B+ 60, B 55, C+ 50, C 46.
- Muddatida yuborilib, botga kechikib yetgan javob qabul qilinadi (Telegram vaqtiga qaraladi) va natijalar qayta hisoblanadi.
- Hisobot (`bot/exam.py`): ballar jadvali, savollar qiyinligi, darajalar soni, guruhlar o‘rtachasi, KR-20.
