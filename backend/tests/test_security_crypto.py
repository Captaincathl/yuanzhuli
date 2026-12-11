"""落库加密的缝：同一把主密钥可逆，换了密钥或密文被动过就必须失败。"""

import base64

import pytest

from app.config import settings
from app.security import crypto

KEY_A = base64.b64encode(b"a" * 32).decode()
KEY_B = base64.b64encode(b"b" * 32).decode()


@pytest.fixture(autouse=True)
def _master_key(monkeypatch):
    monkeypatch.setattr(settings, "master_key", KEY_A)


def test_ciphertext_hides_the_plaintext_and_roundtrips() -> None:
    secret = "张三 13800138000 zhangsan@example.com"

    blob = crypto.encrypt_text(secret)

    assert secret.encode("utf-8") not in blob
    assert crypto.decrypt_text(blob) == secret


def test_each_encryption_uses_a_fresh_nonce() -> None:
    first = crypto.encrypt_text("同一段明文")
    second = crypto.encrypt_text("同一段明文")

    assert first != second
    assert crypto.decrypt_text(first) == crypto.decrypt_text(second) == "同一段明文"


def test_tampered_ciphertext_is_rejected() -> None:
    blob = bytearray(crypto.encrypt_text("整段简历原文"))
    blob[-1] ^= 0x01

    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_text(bytes(blob))


def test_wrong_master_key_cannot_decrypt(monkeypatch) -> None:
    blob = crypto.encrypt_text("整段简历原文")

    monkeypatch.setattr(settings, "master_key", KEY_B)

    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_text(blob)


def test_missing_or_malformed_master_key_is_a_config_error(monkeypatch) -> None:
    monkeypatch.setattr(settings, "master_key", "")
    with pytest.raises(crypto.CryptoConfigError):
        crypto.encrypt_text("x")

    monkeypatch.setattr(settings, "master_key", "not-base64")
    with pytest.raises(crypto.CryptoConfigError):
        crypto.encrypt_text("x")

    # 长度不是 32 字节的密钥同样不能用：AES-256 没有“差不多”。
    monkeypatch.setattr(settings, "master_key", base64.b64encode(b"short").decode())
    with pytest.raises(crypto.CryptoConfigError):
        crypto.encrypt_text("x")
