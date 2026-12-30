"""Test faylini shifrlaydi: python tools/shifrla.py KALIT_FAYLI test.json testlar/1-dars.enc
Kalit fayli bo‘lmasa, yangisi yaratiladi. Kalit va .json repoga qo‘yilmaydi."""
import json
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot.grading import parse_test  # noqa: E402

keyfile, src, dst = map(Path, sys.argv[1:4])
if not keyfile.exists():
    with os.fdopen(os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(Fernet.generate_key())
items = json.loads(src.read_text(encoding="utf-8"))
for d in items:
    parse_test(d)
dst.write_bytes(Fernet(keyfile.read_bytes().strip()).encrypt(json.dumps(items, ensure_ascii=False).encode()))
