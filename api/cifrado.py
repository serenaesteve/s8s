"""Credenciales cifradas (AES-256-GCM) con la clave del servidor.

La clave vive en <datos>/clave.secreta (solo la lee el usuario del servicio). Cada credencial va atada a
su cuenta: el texto cifrado de una cuenta no se puede copiar a otra.
"""

import base64
import json
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Cofre:
    def __init__(self, directorio):
        ruta = Path(directorio) / "clave.secreta"
        if not ruta.exists():
            ruta.write_bytes(secrets.token_bytes(32))
            os.chmod(ruta, 0o600)
        self._aes = AESGCM(ruta.read_bytes())

    def cerrar(self, usuario_id, datos):
        nonce = secrets.token_bytes(12)
        texto = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        return base64.b64encode(nonce + self._aes.encrypt(nonce, texto, f"s8s:cred:{usuario_id}".encode())).decode()

    def abrir(self, usuario_id, cifrado):
        crudo = base64.b64decode(cifrado)
        try:
            return json.loads(self._aes.decrypt(crudo[:12], crudo[12:], f"s8s:cred:{usuario_id}".encode()))
        except InvalidTag:
            raise ValueError("credencial dañada o de otra cuenta") from None
