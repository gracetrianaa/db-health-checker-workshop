from __future__ import annotations

import os
import re

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings

SECRET_REFERENCE_PATTERN = re.compile(r"^env:[A-Za-z_][A-Za-z0-9_]*$")


class CredentialEncryptionUnavailable(Exception):
    """Raised when CREDENTIAL_ENCRYPTION_KEY is not configured."""


class CredentialDecryptionError(Exception):
    """Raised when a stored credential cannot be decrypted with the current key."""


class SecretReferenceUnavailable(Exception):
    """Raised when an external secret reference cannot be resolved."""


def validate_secret_reference(value: str) -> str:
    if not SECRET_REFERENCE_PATTERN.fullmatch(value):
        raise ValueError(
            "Secret reference must use the 'env:VARIABLE_NAME' format, "
            "for example 'env:CORE_BANKING_DB_PASSWORD'."
        )
    return value


def encrypt_password(settings: Settings, plaintext: str) -> str:
    key = settings.credential_encryption_key
    if key is None:
        raise CredentialEncryptionUnavailable
    token = Fernet(key.get_secret_value().encode("ascii")).encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt_password(settings: Settings, ciphertext: str) -> str:
    key = settings.credential_encryption_key
    if key is None:
        raise CredentialEncryptionUnavailable
    try:
        plaintext = Fernet(key.get_secret_value().encode("ascii")).decrypt(ciphertext.encode("ascii"))
    except InvalidToken as exc:
        raise CredentialDecryptionError from exc
    return plaintext.decode("utf-8")


def resolve_secret_reference(reference: str) -> str:
    """Resolve an external secret reference (currently the 'env:' scheme only)."""

    if not SECRET_REFERENCE_PATTERN.fullmatch(reference):
        raise SecretReferenceUnavailable
    value = os.environ.get(reference.removeprefix("env:"))
    if value is None or value == "":
        raise SecretReferenceUnavailable
    return value
