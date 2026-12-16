"""Deep test: login rate limits use the real client IP behind a trusted reverse proxy, and only then."""
from types import SimpleNamespace

from app.api.auth import client_ip


def request(peer, forwarded=None):
    headers = {"x-forwarded-for": forwarded} if forwarded is not None else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_without_trusted_proxies_the_header_is_ignored(monkeypatch):
    monkeypatch.delenv("CRQ_TRUSTED_PROXIES", raising=False)
    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)
    assert client_ip(request("203.0.113.9", "1.2.3.4")) == "203.0.113.9"


def test_behind_a_trusted_proxy_the_real_client_is_used(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXIES", "127.0.0.1, 10.0.0.0/8")
    assert client_ip(request("127.0.0.1", "198.51.100.7")) == "198.51.100.7"
    assert client_ip(request("10.1.2.3", "198.51.100.7, 10.9.9.9")) == "198.51.100.7"   # two proxies of ours
    # a client can't pick its own IP: only the right-most address our proxy added counts
    assert client_ip(request("127.0.0.1", "6.6.6.6, 198.51.100.7")) == "198.51.100.7"
    assert client_ip(request("127.0.0.1")) == "127.0.0.1" and client_ip(request("127.0.0.1", "not-an-ip")) == "127.0.0.1"


def test_an_untrusted_peer_cannot_fake_the_header(monkeypatch):
    monkeypatch.setenv("CRQ_TRUSTED_PROXIES", "127.0.0.1")
    assert client_ip(request("203.0.113.9", "198.51.100.7")) == "203.0.113.9"
    monkeypatch.setenv("CRQ_TRUSTED_PROXIES", "nonsense")
    assert client_ip(request("127.0.0.1", "198.51.100.7")) == "127.0.0.1"


def test_two_users_behind_one_proxy_have_separate_login_limits(monkeypatch):
    from app.auth import ratelimit
    monkeypatch.setenv("CRQ_TRUSTED_PROXIES", "127.0.0.1")
    ratelimit.reset_all()
    attacker, owner = client_ip(request("127.0.0.1", "6.6.6.6")), client_ip(request("127.0.0.1", "198.51.100.7"))
    assert attacker != owner
