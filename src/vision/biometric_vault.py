"""Encrypted Biometric Vault (Windows DPAPI DEK + AES-256-GCM + SQLite secure_delete + key rotation)."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import struct
import subprocess
import time
from typing import Any, Dict, List, Optional, Sequence

from src.interface.auth import dpapi_protect, dpapi_unprotect

CRYPTO_PYTHON = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03d\python_env\Scripts\python.exe"
VALID_MODALITIES = ("face", "speaker")

_AESGCM_WORKER = r"""
import base64, json, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

req = json.loads(sys.stdin.read())
key = base64.b64decode(req["key"])
nonce = base64.b64decode(req["nonce"])
data = base64.b64decode(req["data"])
aad = base64.b64decode(req["aad"])
if req["op"] == "enc":
    out = AESGCM(key).encrypt(nonce, data, aad)
elif req["op"] == "dec":
    out = AESGCM(key).decrypt(nonce, data, aad)
else:
    raise ValueError(f"Unknown op: {req['op']}")
print(base64.b64encode(out).decode("ascii"))
"""


def _run_aesgcm(op: str, key: bytes, nonce: bytes, data: bytes, aad: bytes) -> bytes:
    payload = json.dumps({
        "op": op,
        "key": base64.b64encode(key).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "data": base64.b64encode(data).decode("ascii"),
        "aad": base64.b64encode(aad).decode("ascii"),
    })
    proc = subprocess.run(
        [CRYPTO_PYTHON, "-c", _AESGCM_WORKER],
        input=payload,
        capture_output=True,
        text=True,
        timeout=15.0,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"AESGCM worker failed: {proc.stderr.strip()}")
    return base64.b64decode(proc.stdout.strip().splitlines()[-1])


class BiometricVault:
    """Stores consent-based face & speaker embeddings encrypted at rest; never logs raw vectors."""

    def __init__(self, db_path: str, dek_path: Optional[str] = None) -> None:
        self.db_path = db_path
        self.dek_path = dek_path
        if db_path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA secure_delete = ON")
        if db_path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")

        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vault_meta (
                    k TEXT PRIMARY KEY,
                    v TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bio_templates_v2 (
                    user_id TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    key_ver INTEGER NOT NULL,
                    nonce BLOB NOT NULL,
                    ct BLOB NOT NULL,
                    consent_ts REAL NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, modality)
                )
                """
            )

        row = self._conn.execute("SELECT v FROM vault_meta WHERE k = 'key_ver'").fetchone()
        self._key_ver = int(row[0]) if row else 1
        if not row:
            with self._conn:
                self._conn.execute("INSERT OR IGNORE INTO vault_meta (k, v) VALUES ('key_ver', ?)", (str(self._key_ver),))

        if dek_path is not None:
            if os.path.exists(dek_path):
                with open(dek_path, "rb") as f:
                    self._dek = dpapi_unprotect(f.read())
            else:
                os.makedirs(os.path.dirname(os.path.abspath(dek_path)), exist_ok=True)
                self._dek = os.urandom(32)
                self._write_dek_file(self._dek)
        else:
            self._dek = os.urandom(32)

    def _write_dek_file(self, dek: bytes) -> None:
        if self.dek_path is None:
            return
        tmp_p = f"{self.dek_path}.tmp"
        with open(tmp_p, "wb") as f:
            f.write(dpapi_protect(dek))
        os.replace(tmp_p, self.dek_path)

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def _validate_modality(modality: str) -> str:
        mod = (modality or "").strip().lower()
        if mod not in VALID_MODALITIES:
            raise ValueError(f"Invalid modality '{modality}'; expected one of {VALID_MODALITIES}")
        return mod

    @staticmethod
    def _check_ownership(user_id: str, actor_user_id: Optional[str], actor_is_admin: bool) -> None:
        if actor_user_id is not None and actor_user_id != user_id and not actor_is_admin:
            raise PermissionError(f"User '{actor_user_id}' cannot access or modify biometric profile for '{user_id}'")

    def enroll(
        self,
        user_id: str,
        embedding: Sequence[float],
        explicit_consent: bool,
        modality: str = "face",
        actor_user_id: Optional[str] = None,
        actor_is_admin: bool = False,
    ) -> None:
        if not explicit_consent:
            raise PermissionError("Explicit user consent is required before biometric enrollment")
        if not user_id or not user_id.strip():
            raise ValueError("user_id required")
        mod = self._validate_modality(modality)
        self._check_ownership(user_id, actor_user_id, actor_is_admin)

        vec = [float(v) for v in embedding]
        if not vec:
            raise ValueError("Biometric embedding cannot be empty")
        raw = struct.pack(f"{len(vec)}f", *vec)
        nonce = os.urandom(12)
        aad = f"{user_id}|{mod}|v{self._key_ver}".encode("utf-8")
        ct = _run_aesgcm("enc", self._dek, nonce, raw, aad)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO bio_templates_v2 (user_id, modality, key_ver, nonce, ct, consent_ts, revoked)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(user_id, modality) DO UPDATE SET
                    key_ver=excluded.key_ver,
                    nonce=excluded.nonce,
                    ct=excluded.ct,
                    consent_ts=excluded.consent_ts,
                    revoked=0
                """,
                (user_id, mod, self._key_ver, nonce, ct, time.time()),
            )

    def list_enrolled_user_ids(self, modality: str = "face") -> List[str]:
        mod = self._validate_modality(modality)
        rows = self._conn.execute(
            "SELECT user_id FROM bio_templates_v2 WHERE modality = ? AND revoked = 0",
            (mod,),
        ).fetchall()
        return [str(r[0]) for r in rows]

    def get_consent_record(
        self,
        user_id: str,
        modality: str = "face",
        actor_user_id: Optional[str] = None,
        actor_is_admin: bool = False,
    ) -> Dict[str, Any]:
        mod = self._validate_modality(modality)
        self._check_ownership(user_id, actor_user_id, actor_is_admin)
        row = self._conn.execute(
            "SELECT key_ver, consent_ts, revoked FROM bio_templates_v2 WHERE user_id = ? AND modality = ?",
            (user_id, mod),
        ).fetchone()
        if not row or int(row[2]) != 0:
            return {"user_id": user_id, "modality": mod, "enrolled": False}
        return {
            "user_id": user_id,
            "modality": mod,
            "enrolled": True,
            "key_ver": int(row[0]),
            "consent_ts": float(row[1]),
        }

    def get_all_active_templates(self, modality: str = "face") -> Dict[str, List[float]]:
        mod = self._validate_modality(modality)
        rows = self._conn.execute(
            "SELECT user_id, key_ver, nonce, ct FROM bio_templates_v2 WHERE modality = ? AND revoked = 0",
            (mod,),
        ).fetchall()
        out: Dict[str, List[float]] = {}
        for uid, kver, nonce, ct in rows:
            aad = f"{uid}|{mod}|v{kver}".encode("utf-8")
            plain = _run_aesgcm("dec", self._dek, bytes(nonce), bytes(ct), aad)
            if len(plain) % 4 != 0 or len(plain) == 0:
                raise ValueError(f"Corrupt biometric payload length for {uid}/{mod}")
            count = len(plain) // 4
            out[str(uid)] = list(struct.unpack(f"{count}f", plain))
        return out

    def rotate_key(self) -> int:
        """Rotates DEK, re-encrypts all active templates atomically, and increments key_ver."""
        rows = self._conn.execute(
            "SELECT user_id, modality, key_ver, nonce, ct FROM bio_templates_v2 WHERE revoked = 0"
        ).fetchall()
        decrypted: List[tuple[str, str, bytes]] = []
        for uid, mod, kver, nonce, ct in rows:
            aad = f"{uid}|{mod}|v{kver}".encode("utf-8")
            plain = _run_aesgcm("dec", self._dek, bytes(nonce), bytes(ct), aad)
            decrypted.append((str(uid), str(mod), plain))

        new_ver = self._key_ver + 1
        new_dek = os.urandom(32)
        reencrypted: List[tuple[int, bytes, bytes, str, str]] = []
        for uid, mod, plain in decrypted:
            new_nonce = os.urandom(12)
            new_aad = f"{uid}|{mod}|v{new_ver}".encode("utf-8")
            new_ct = _run_aesgcm("enc", new_dek, new_nonce, plain, new_aad)
            reencrypted.append((new_ver, new_nonce, new_ct, uid, mod))

        with self._conn:
            for new_ver_i, new_nonce, new_ct, uid, mod in reencrypted:
                self._conn.execute(
                    "UPDATE bio_templates_v2 SET key_ver = ?, nonce = ?, ct = ? WHERE user_id = ? AND modality = ?",
                    (new_ver_i, new_nonce, new_ct, uid, mod),
                )
            self._conn.execute("UPDATE vault_meta SET v = ? WHERE k = 'key_ver'", (str(new_ver),))

        self._write_dek_file(new_dek)
        self._dek = new_dek
        self._key_ver = new_ver
        return new_ver

    def revoke_and_delete(
        self,
        user_id: str,
        modality: Optional[str] = None,
        actor_user_id: Optional[str] = None,
        actor_is_admin: bool = False,
    ) -> bool:
        self._check_ownership(user_id, actor_user_id, actor_is_admin)
        with self._conn:
            if modality is not None:
                mod = self._validate_modality(modality)
                cur = self._conn.execute(
                    "DELETE FROM bio_templates_v2 WHERE user_id = ? AND modality = ?",
                    (user_id, mod),
                )
            else:
                cur = self._conn.execute(
                    "DELETE FROM bio_templates_v2 WHERE user_id = ?",
                    (user_id,),
                )
        if self.db_path != ":memory:":
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return cur.rowcount > 0
