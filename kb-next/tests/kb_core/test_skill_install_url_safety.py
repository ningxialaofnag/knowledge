"""A-41：技能 install_url 的公网地址与重定向校验。

install_url 目前没有 HTTP 入口调用，但作为潜在 SSRF 面，下载前必须拒绝
本机/内网/保留地址，并且每一跳重定向都要重新校验。
"""
from __future__ import annotations

import socket

import pytest

from kb_core import skills


def _addr(ip: str):
    return [(socket.AF_INET6 if ':' in ip else socket.AF_INET, socket.SOCK_STREAM,
             6, '', (ip, 443))]


@pytest.mark.parametrize('url', [
    'ftp://example.com/skill.md',
    'file:///etc/passwd',
    'https://user:pass@example.com/skill.md',
    'example.com/skill.md',
])
def test_rejects_non_http_or_credentials(url):
    with pytest.raises(ValueError):
        skills._assert_public_url(url)


@pytest.mark.parametrize('url', [
    'http://127.0.0.1/skill.md',
    'http://10.1.2.3/skill.md',  # test placeholder
    'http://172.16.0.1/skill.md',  # test placeholder
    'http://192.168.1.5/skill.md',  # test placeholder
    'http://169.254.169.254/latest/meta-data',
    'http://0.0.0.0/skill.md',
    'http://[::1]/skill.md',
    'http://[::ffff:127.0.0.1]/skill.md',
    'http://localhost/skill.md',
])
def test_rejects_private_and_local_literals(url):
    with pytest.raises(ValueError):
        skills._assert_public_url(url)


def test_rejects_hostname_resolving_to_private(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: _addr('10.0.0.5'))  # test placeholder
    with pytest.raises(ValueError):
        skills._assert_public_url('https://internal.example/skill.md')


def test_rejects_hostname_with_any_private_answer(monkeypatch):
    answers = _addr('93.184.216.34') + _addr('127.0.0.1')
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: answers)
    with pytest.raises(ValueError):
        skills._assert_public_url('https://mixed.example/skill.md')


def test_public_url_is_fetched(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: _addr('93.184.216.34'))
    seen = {}

    class Response:
        headers = {'Content-Type': 'text/markdown; charset=utf-8'}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, n=-1):
            return b'---\nid: demo\nname: Demo\n---\n# hi'

    class Opener:
        def open(self, req, timeout=None):
            seen['url'] = req.full_url
            seen['timeout'] = timeout
            return Response()

    monkeypatch.setattr(skills.urllib.request, 'build_opener', lambda *h, **k: Opener())
    data, ctype = skills._http_get('https://example.com/skill.md', timeout=7)
    assert data.startswith(b'---')
    assert 'markdown' in ctype
    assert seen == {'url': 'https://example.com/skill.md', 'timeout': 7}


def test_redirect_to_private_is_rejected():
    handler = skills._PublicOnlyRedirectHandler()
    with pytest.raises(ValueError):
        handler.redirect_request(None, None, 302, 'Found', {}, 'http://127.0.0.1/secret')


def test_install_url_does_not_open_private_target(monkeypatch):
    called = {'n': 0}
    monkeypatch.setattr(skills.urllib.request, 'build_opener',
                        lambda *h, **k: called.__setitem__('n', called['n'] + 1))
    with pytest.raises(ValueError):
        skills.install_url('http://127.0.0.1/skill.md')
    assert called['n'] == 0
