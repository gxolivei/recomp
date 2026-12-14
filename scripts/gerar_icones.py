"""Generates the gym PWA icons (web/app/icon-192.png, icon-512.png): black square, lime disc. Stdlib only.

Run once from the project root: python3 scripts/gerar_icones.py
"""
import struct
import zlib
from pathlib import Path

VERDE = (0xD4, 0xFF, 0x3A)
RAIO = 0.30  # disc radius as a fraction of the side; maskable icons keep it inside the safe zone


def png(lado: int) -> bytes:
    c, r = lado / 2, lado * RAIO
    linhas = bytearray()
    for y in range(lado):
        linhas.append(0)  # filter: none
        for x in range(lado):
            # coverage from the distance to the edge: one pixel of antialiasing
            d = ((x + 0.5 - c) ** 2 + (y + 0.5 - c) ** 2) ** 0.5
            a = min(1.0, max(0.0, r - d + 0.5))
            linhas.extend(round(v * a) for v in VERDE)

    def bloco(tipo: bytes, dados: bytes) -> bytes:
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))

    ihdr = struct.pack(">IIBBBBB", lado, lado, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", ihdr) + bloco(b"IDAT", zlib.compress(bytes(linhas), 9))
            + bloco(b"IEND", b""))


if __name__ == "__main__":
    pasta = Path(__file__).resolve().parent.parent / "web" / "app"
    for lado in (192, 512):
        (pasta / f"icon-{lado}.png").write_bytes(png(lado))
        print(pasta / f"icon-{lado}.png")
