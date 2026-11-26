"""Comptes : Microsoft (connexion par code, comme sur une console) et hors-ligne.

La connexion Microsoft passe par une « application Azure » dont l'identifiant (client ID) est
réglable dans les paramètres. Microsoft → Xbox Live → XSTS → Minecraft.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import asdict, dataclass

from . import net, paths, settings

MS_DEVICE = "https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode"
MS_TOKEN = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
SCOPE = "XboxLive.signin offline_access"


class AuthError(Exception):
    pass


@dataclass
class Account:
    kind: str            # msa | offline
    name: str
    uuid: str
    access_token: str = "0"
    expires_at: float = 0
    refresh_token: str = ""
    xuid: str = ""

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.uuid}"


# ---------------------------------------------------------------- stockage


def load_accounts() -> tuple[list[Account], str | None]:
    data = paths.read_json(paths.ACCOUNTS_FILE, {}) or {}
    accs = [Account(**a) for a in data.get("accounts", [])]
    return accs, data.get("selected")


def save_accounts(accs: list[Account], selected: str | None) -> None:
    paths.write_json(paths.ACCOUNTS_FILE, {"accounts": [asdict(a) for a in accs], "selected": selected}, private=True)


def upsert(acc: Account, select: bool = True) -> None:
    accs, sel = load_accounts()
    accs = [a for a in accs if a.key != acc.key] + [acc]
    save_accounts(accs, acc.key if select or not sel else sel)


def remove(key: str) -> None:
    accs, sel = load_accounts()
    accs = [a for a in accs if a.key != key]
    if sel == key:
        sel = accs[0].key if accs else None
    save_accounts(accs, sel)


def selected_account() -> Account | None:
    accs, sel = load_accounts()
    return next((a for a in accs if a.key == sel), accs[0] if accs else None)


# ---------------------------------------------------------------- hors-ligne


def offline_uuid(name: str) -> str:
    """Même UUID que les serveurs Java en mode hors-ligne (UUID.nameUUIDFromBytes)."""
    h = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode()).digest())
    h[6] = (h[6] & 0x0F) | 0x30
    h[8] = (h[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(h)))


def offline_account(name: str) -> Account:
    name = name.strip()
    if not (3 <= len(name) <= 16) or not all(c.isalnum() or c == "_" for c in name):
        raise AuthError("Le pseudo doit faire 3 à 16 caractères (lettres, chiffres, _).")
    return Account("offline", name, offline_uuid(name))


# ---------------------------------------------------------------- launcher officiel


def official_account() -> Account:
    """Pseudo-compte : la connexion est faite par le launcher officiel de Minecraft."""
    return Account("official", "Launcher officiel", "00000000-0000-0000-0000-000000000000")


# ---------------------------------------------------------------- Microsoft


def client_id() -> str:
    cid = (settings.get("azure_client_id") or "").strip()
    if not cid:
        raise AuthError("Aucun identifiant d'application Azure n'est configuré.\n"
                        "Ouvre Paramètres → Compte Microsoft pour le renseigner.")
    return cid


def start_device_login() -> dict:
    """Démarre la connexion : renvoie {user_code, verification_uri, device_code, interval, expires_in}."""
    r = net.client.post(MS_DEVICE, data={"client_id": client_id(), "scope": SCOPE})
    if r.status_code != 200:
        raise AuthError(f"Microsoft a refusé la demande : {r.json().get('error_description', r.text)[:300]}")
    return r.json()


def poll_device_login(flow: dict, cancelled=lambda: False) -> Account:
    interval = flow.get("interval", 5)
    deadline = time.time() + flow.get("expires_in", 900)
    while time.time() < deadline:
        if cancelled():
            raise AuthError("Connexion annulée.")
        time.sleep(interval)
        r = net.client.post(MS_TOKEN, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            "client_id": client_id(), "device_code": flow["device_code"]})
        data = r.json()
        err = data.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            interval += 5
            continue
        if err:
            raise AuthError(data.get("error_description", err)[:300])
        return _minecraft_login(data["access_token"], data.get("refresh_token", ""))
    raise AuthError("Le code a expiré, recommence.")


def _minecraft_login(ms_token: str, refresh_token: str) -> Account:
    xbl = net.client.post("https://user.auth.xboxlive.com/user/authenticate", json={
        "Properties": {"AuthMethod": "RPS", "SiteName": "user.auth.xboxlive.com", "RpsTicket": f"d={ms_token}"},
        "RelyingParty": "http://auth.xboxlive.com", "TokenType": "JWT"})
    if xbl.status_code != 200:
        raise AuthError(f"Xbox Live a refusé la connexion ({xbl.status_code}).")
    xbl_token = xbl.json()["Token"]
    xsts = net.client.post("https://xsts.auth.xboxlive.com/xsts/authorize", json={
        "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
        "RelyingParty": "rp://api.minecraftservices.com/", "TokenType": "JWT"})
    if xsts.status_code == 401:
        code = xsts.json().get("XErr")
        raise AuthError({2148916233: "Ce compte Microsoft n'a pas de profil Xbox. Connecte-toi une fois sur xbox.com.",
                         2148916238: "Compte enfant : il doit être ajouté à une famille Microsoft."}.get(code, f"Erreur Xbox {code}"))
    xsts.raise_for_status()
    xj = xsts.json()
    uhs = xj["DisplayClaims"]["xui"][0]["uhs"]
    mc = net.client.post("https://api.minecraftservices.com/authentication/login_with_xbox",
                         json={"identityToken": f"XBL3.0 x={uhs};{xj['Token']}"})
    if mc.status_code == 403:
        raise AuthError("Mojang refuse cette application Azure : elle n'a pas encore été autorisée pour Minecraft.\n"
                        "Il faut faire la demande sur https://aka.ms/mce-reviewappid (voir README).")
    mc.raise_for_status()
    mcj = mc.json()
    token = mcj["access_token"]
    prof = net.client.get("https://api.minecraftservices.com/minecraft/profile",
                          headers={"Authorization": f"Bearer {token}"})
    if prof.status_code == 404:
        raise AuthError("Ce compte ne possède pas Minecraft Java Edition.")
    prof.raise_for_status()
    p = prof.json()
    pid = p["id"]
    return Account("msa", p["name"], str(uuid.UUID(pid)), token, time.time() + mcj.get("expires_in", 86400) - 300,
                   refresh_token, xj["DisplayClaims"]["xui"][0].get("xid", ""))


def ensure_fresh(acc: Account) -> Account:
    """Renouvelle le jeton Minecraft s'il a expiré (sans redemander de code)."""
    if acc.kind != "msa" or time.time() < acc.expires_at:
        return acc
    if not acc.refresh_token:
        raise AuthError("Session expirée : reconnecte ton compte Microsoft.")
    r = net.client.post(MS_TOKEN, data={"grant_type": "refresh_token", "client_id": client_id(),
                                        "refresh_token": acc.refresh_token, "scope": SCOPE})
    if r.status_code != 200:
        raise AuthError("Session expirée : reconnecte ton compte Microsoft (Comptes → Ajouter).")
    d = r.json()
    new = _minecraft_login(d["access_token"], d.get("refresh_token", acc.refresh_token))
    upsert(new, select=False)
    return new
