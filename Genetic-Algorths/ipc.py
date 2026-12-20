"""Utilidades de comunicación local (IPC) sobre TCP loopback (127.0.0.1) con NDJSON.

Permite la comunicación entre el proceso principal (Monitor) y los procesos hijo
independientes (`child_main.py`) de forma nativa en Windows/Linux sin requerir
un servidor XMPP externo ni Docker.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any


async def send_json(writer: asyncio.StreamWriter, payload: dict[str, Any]) -> None:
    """Envía un diccionario serializado como una línea JSON (NDJSON) y vacía el buffer."""
    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    writer.write(data)
    await writer.drain()


async def send_one_message(host: str, port: int, payload: dict[str, Any]) -> None:
    """Abre una conexión TCP efímera, envía un mensaje NDJSON y la cierra."""
    reader, writer = await asyncio.open_connection(host, port)
    try:
        await send_json(writer, payload)
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
