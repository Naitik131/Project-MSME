"""Encrypted credential storage.

Secrets are encrypted with Fernet (AES + HMAC) using a key from the
INTEGRATION_CREDENTIAL_KEY environment variable and stored in the
integration_credentials table. Only the manager reads them, to build a
ConnectorContext; they are never returned by the API or given to agents.

Generate a key:  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""
import json
import os
import secrets

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select

from database.models import IntegrationCredential

KEY_ENV = "INTEGRATION_CREDENTIAL_KEY"


class CredentialStoreError(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = os.getenv(KEY_ENV)
    if not key:
        raise CredentialStoreError(
            f"{KEY_ENV} is not configured; refusing to store credentials."
        )
    try:
        return Fernet(key.encode())
    except ValueError as exc:
        raise CredentialStoreError(f"{KEY_ENV} is not a valid Fernet key.") from exc


def put(session, workspace_id: int, values: dict) -> str:
    """Encrypt and store; returns an opaque reference."""
    token = _fernet().encrypt(json.dumps(values).encode()).decode()
    ref = f"cred_{secrets.token_urlsafe(24)}"
    session.add(IntegrationCredential(workspace_id=workspace_id, ref=ref, ciphertext=token))
    return ref


def get(session, workspace_id: int, ref: str) -> dict:
    row = session.scalar(
        select(IntegrationCredential).where(
            IntegrationCredential.ref == ref,
            IntegrationCredential.workspace_id == workspace_id,
        )
    )
    if row is None:
        raise CredentialStoreError("Credential not found for this workspace.")
    try:
        return json.loads(_fernet().decrypt(row.ciphertext.encode()))
    except InvalidToken as exc:
        raise CredentialStoreError("Credential could not be decrypted.") from exc


def remove(session, workspace_id: int, ref: str) -> None:
    session.execute(
        delete(IntegrationCredential).where(
            IntegrationCredential.ref == ref,
            IntegrationCredential.workspace_id == workspace_id,
        )
    )
