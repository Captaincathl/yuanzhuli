"""字段级加密：AES-256-GCM，主密钥只来自环境变量。

密文格式固定为 `版本(1) | nonce(12) | 密文+tag`。版本字节留给以后换算法/换密钥
方案；现在只有 v1（`MASTER_KEY` 是 base64 的 32 字节）。

这里的失败都**不允许降级**：密钥缺失、长度不对、密钥换了、密文被改，都必须抛错。
静默返回空串或原文会让“敏感字段已加密”变成一句谎话。
"""

from __future__ import annotations

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..config import settings
from ..errors import AppError

_VERSION = b"\x01"
_NONCE_BYTES = 12
_KEY_BYTES = 32
_AAD = b"yuanzhuli/resume/v1"


class CryptoConfigError(AppError):
    """服务端没有可用的主密钥：属于部署配置问题，不是用户输入问题。"""

    status_code = 503
    code = "crypto_unconfigured"


class DecryptionError(RuntimeError):
    """密文损坏，或不是用当前主密钥加密的。"""


def encrypt_text(plaintext: str) -> bytes:
    nonce = os.urandom(_NONCE_BYTES)
    sealed = AESGCM(_master_key()).encrypt(nonce, plaintext.encode("utf-8"), _AAD)
    return _VERSION + nonce + sealed


def decrypt_text(blob: bytes) -> str:
    if not blob or len(blob) <= 1 + _NONCE_BYTES or blob[:1] != _VERSION:
        raise DecryptionError("密文格式无法识别")
    nonce = blob[1 : 1 + _NONCE_BYTES]
    sealed = blob[1 + _NONCE_BYTES :]
    try:
        plaintext = AESGCM(_master_key()).decrypt(nonce, sealed, _AAD)
    except (InvalidTag, ValueError) as exc:  # 密钥不对或被篡改都走这里
        raise DecryptionError("密文无法解密") from exc
    return plaintext.decode("utf-8")


def _master_key() -> bytes:
    raw = (settings.master_key or "").strip()
    if not raw:
        raise CryptoConfigError("MASTER_KEY 未配置，敏感字段无法加密")
    try:
        key = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CryptoConfigError("MASTER_KEY 必须是 base64 编码的 32 字节") from exc
    if len(key) != _KEY_BYTES:
        raise CryptoConfigError("MASTER_KEY 必须是 base64 编码的 32 字节")
    return key
