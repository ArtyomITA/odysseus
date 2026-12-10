"""Vergilius dev login "admin1": only from this computer, and only until another
admin exists that was created after it. Real AuthManager on a temp dir, no mocks of
the account logic; the routes are called directly like the other auth tests do."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response

from core import auth
from core.auth import DEV_USER, is_direct_loopback
from routes.auth_routes import SESSION_COOKIE, LoginRequest, setup_auth_routes

PW = "pw12345"


def _mgr(tmp_path, utenti):
    """utenti: {nome: (is_admin, created)}; stessa password per tutti."""
    m = auth.AuthManager(str(tmp_path / "auth.json"))
    for nome, (admin, creato) in utenti.items():
        assert m.create_user(nome, PW, is_admin=admin)
        m._config["users"][nome]["created"] = creato
    return m


def _req(host="127.0.0.1", headers=None, token=None):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers=headers or {},
                           cookies={SESSION_COOKIE: token} if token else {},
                           url=SimpleNamespace(scheme="http"))


def _route(m, path, method):
    for r in setup_auth_routes(m).routes:
        if getattr(r, "path", "") == path and method in getattr(r, "methods", set()):
            return r.endpoint
    raise AssertionError(path)


def _login(m, nome, request, pw=PW):
    return asyncio.run(_route(m, "/api/auth/login", "POST")(
        body=LoginRequest(username=nome, password=pw), request=request, response=Response()))


@pytest.mark.parametrize("utenti,chiuso", [
    ({DEV_USER: (True, 100)}, False),                                   # solo lui
    ({DEV_USER: (True, 100), "adrian": (True, 200)}, True),             # altro admin creato dopo
    ({DEV_USER: (True, 100), "adrian": (True, 50)}, False),             # altro admin piu' vecchio
    ({DEV_USER: (True, 100), "ospite": (False, 200)}, False),           # utente non admin
    ({DEV_USER: (True, 100), "adrian": (True, 100)}, False),            # stesso istante: non "dopo"
    ({"adrian": (True, 200)}, False),                                   # admin1 non esiste
])
def test_quando_admin1_e_chiuso(tmp_path, utenti, chiuso):
    assert _mgr(tmp_path, utenti).dev_user_closed() is chiuso


def test_le_sessioni_di_admin1_muoiono_quando_si_chiude(tmp_path):
    m = _mgr(tmp_path, {DEV_USER: (True, 100), "ospite": (False, 150)})
    t_dev, t_ospite = m.create_session_trusted(DEV_USER), m.create_session_trusted("ospite")
    assert m.validate_token(t_dev) and m.get_username_for_token(t_dev) == DEV_USER
    assert m.create_user("adrian", PW, is_admin=True)
    m._config["users"]["adrian"]["created"] = 200
    assert m.validate_token(t_dev) is False and m.get_username_for_token(t_dev) is None
    assert m.validate_token(t_ospite) is True          # gli altri utenti non si toccano
    assert DEV_USER in m.users                          # l'account resta, non si cancella
    assert t_dev not in auth.AuthManager(str(tmp_path / "auth.json"))._sessions  # tolta anche dal disco


def test_get_username_chiuso_prima_di_validate(tmp_path):
    m = _mgr(tmp_path, {DEV_USER: (True, 100), "adrian": (True, 200)})
    assert m.get_username_for_token(m.create_session_trusted(DEV_USER)) is None


def test_login_da_questo_computer_con_admin1_aperto(tmp_path):
    m = _mgr(tmp_path, {DEV_USER: (True, 100)})
    assert _login(m, DEV_USER, _req()) == {"ok": True, "username": DEV_USER}


@pytest.mark.parametrize("host,headers", [
    ("192.168.1.20", {}),                                   # un altro computer
    ("127.0.0.1", {"x-forwarded-for": "8.8.8.8"}),          # tunnel/proxy che arriva da loopback
    ("127.0.0.1", {"cf-connecting-ip": "8.8.8.8"}),
    ("::1", {"forwarded": "for=8.8.8.8"}),
])
def test_login_admin1_non_da_questo_computer_e_rifiutato_con_motivo(tmp_path, host, headers):
    m = _mgr(tmp_path, {DEV_USER: (True, 100)})
    with pytest.raises(HTTPException) as e:
        _login(m, DEV_USER, _req(host, headers))
    assert e.value.status_code == 403 and "solo da questo computer" in e.value.detail
    assert not m._sessions                                   # nessuna sessione creata


def test_login_admin1_chiuso_dice_chiaro_perche(tmp_path):
    m = _mgr(tmp_path, {DEV_USER: (True, 100), "adrian": (True, 200)})
    with pytest.raises(HTTPException) as e:
        _login(m, DEV_USER, _req())
    assert e.value.status_code == 403 and "chiuso" in e.value.detail and "altro amministratore" in e.value.detail
    assert not m._sessions


def test_password_sbagliata_non_rivela_lo_stato_di_admin1(tmp_path):
    m = _mgr(tmp_path, {DEV_USER: (True, 100), "adrian": (True, 200)})
    with pytest.raises(HTTPException) as e:
        _login(m, DEV_USER, _req("192.168.1.20"), pw="sbagliata")
    assert e.value.status_code == 401


def test_gli_altri_utenti_entrano_da_dove_vogliono(tmp_path):
    m = _mgr(tmp_path, {DEV_USER: (True, 100), "adrian": (True, 200)})
    assert _login(m, "adrian", _req("192.168.1.20"))["ok"] is True


def test_status_di_admin1_da_fuori_e_non_autenticato(tmp_path):
    m = _mgr(tmp_path, {DEV_USER: (True, 100)})
    tok = m.create_session_trusted(DEV_USER)
    stato = _route(m, "/api/auth/status", "GET")
    assert asyncio.run(stato(request=_req(token=tok)))["authenticated"] is True
    fuori = asyncio.run(stato(request=_req("192.168.1.20", token=tok)))
    assert fuori["authenticated"] is False and fuori["username"] is None
    tunnel = asyncio.run(stato(request=_req(headers={"x-real-ip": "8.8.8.8"}, token=tok)))
    assert tunnel["authenticated"] is False


@pytest.mark.parametrize("host,headers,atteso", [
    ("127.0.0.1", {}, True), ("::1", {}, True),
    ("10.0.0.5", {}, False), (None, {}, False),
    ("127.0.0.1", {"x-forwarded-host": "x"}, False), ("127.0.0.1", {"cf-ray": "1"}, False),
])
def test_is_direct_loopback(host, headers, atteso):
    req = SimpleNamespace(client=SimpleNamespace(host=host) if host else None, headers=headers)
    assert is_direct_loopback(req) is atteso
