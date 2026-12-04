"""Arranque: `python -m metadatos_orto [--puerto 8765] [--sin-navegador]`."""
from __future__ import annotations

import argparse
import socket
import threading
import webbrowser

import uvicorn

from . import igac


def _puerto_libre(preferido: int) -> int:
    for puerto in range(preferido, preferido + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", puerto)) != 0:
                return puerto
    raise SystemExit("No se encontró un puerto libre.")


def main() -> None:
    args = argparse.ArgumentParser(description="Generador local de metadatos ISO 19139 para ortoimágenes")
    args.add_argument("--puerto", type=int, default=8765)
    args.add_argument("--sin-navegador", action="store_true", help="No abrir el navegador automáticamente")
    opciones = args.parse_args()
    puerto = _puerto_libre(opciones.puerto)
    url = f"http://127.0.0.1:{puerto}/"
    print(f"\n  Metadatos ISO 19139 de ortoimágenes\n  Abra {url} en su navegador (Ctrl+C para detener)\n")
    if not opciones.sin_navegador:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    igac.actualizar_en_segundo_plano()
    uvicorn.run("metadatos_orto.servidor:app", host="127.0.0.1", port=puerto, log_level="warning")


if __name__ == "__main__":
    main()
