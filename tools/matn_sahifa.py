"""Matnli testlarni sahifaga tayyorlash: python tools/matn_sahifa.py FAYL.json [...]
Har matn shifrlanib docs/m/ ga yoziladi, ochadigan kaliti FAYL.json ning o‘ziga («web») qo‘shiladi. To‘g‘ri javoblar docs/m/ ga tushmaydi.
FAYL.json ni ustoz botga yuboradi: u ochiq omborga qo‘yilmaydi."""
import base64
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

sys.path.insert(0, str(Path(__file__).parent.parent))
from bot import matn  # noqa: E402

OUT = Path(__file__).parent.parent / "docs" / "m"


def main(files):
    OUT.mkdir(exist_ok=True)
    for f in map(Path, files):
        items = json.loads(f.read_text("utf-8"))
        for d in items:
            body = matn.parse(d)[4]
            key = matn.web_key(body)
            if not key:         # yangi yoki matni o‘zgargan
                key = base64.urlsafe_b64encode(os.urandom(16)).decode().rstrip("=")
                d["body"]["web"] = f"{matn.web_name(body, key)}.{key}"
            path = OUT / f"{matn.web_name(body, key)}.bin"
            if not path.exists():
                iv = os.urandom(12)
                path.write_bytes(iv + AESGCM(base64.urlsafe_b64decode(key + "==")).encrypt(iv, matn.web_data(body), None))
        f.write_text(json.dumps(items, ensure_ascii=False, indent=0), "utf-8")
        print(f.name, len(items))


if __name__ == "__main__":
    main(sys.argv[1:])
