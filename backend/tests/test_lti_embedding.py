"""Unit tests for the frame-embedding (clickjacking) header helpers (Session 04)."""

from __future__ import annotations

from dataclasses import dataclass

from mira.lti.embedding import (
    X_FRAME_OPTIONS_VALUE,
    compute_frame_ancestors,
    frame_ancestors_header_value,
    origin_of,
)


@dataclass
class _Reg:
    issuer: str
    auth_login_url: str


def test_origin_of_drops_path_and_query():
    assert origin_of("https://canvas.instructure.com/api/lti/authorize_redirect?x=1") == (
        "https://canvas.instructure.com"
    )


def test_origin_of_keeps_explicit_port():
    assert origin_of("https://canvas.test.edu:8443/lti") == "https://canvas.test.edu:8443"


def test_origin_of_assumes_https_for_bare_host():
    assert origin_of("school.instructure.com") == "https://school.instructure.com"


def test_origin_of_rejects_non_http_scheme_and_blank():
    assert origin_of("") is None
    assert origin_of("ftp://x.example") is None
    assert origin_of("   ") is None


def test_compute_frame_ancestors_dedupes_issuer_and_auth_url():
    regs = [
        _Reg(
            issuer="https://canvas.instructure.com",
            auth_login_url="https://canvas.instructure.com/api/lti/authorize_redirect",
        )
    ]
    assert compute_frame_ancestors(regs) == ["https://canvas.instructure.com"]


def test_compute_frame_ancestors_includes_distinct_auth_host_and_config_extra():
    regs = [
        _Reg(
            issuer="https://canvas.instructure.com",
            auth_login_url="https://sso.canvaslms.com/api/lti/authorize_redirect",
        )
    ]
    origins = compute_frame_ancestors(regs, extra=["school.instructure.com"])
    assert origins == [
        "https://canvas.instructure.com",
        "https://sso.canvaslms.com",
        "https://school.instructure.com",
    ]


def test_compute_frame_ancestors_empty_when_nothing_configured():
    assert compute_frame_ancestors([]) == []


def test_frame_ancestors_header_value_always_leads_with_self():
    assert frame_ancestors_header_value([]) == "frame-ancestors 'self'"
    assert frame_ancestors_header_value(["https://canvas.instructure.com"]) == (
        "frame-ancestors 'self' https://canvas.instructure.com"
    )


def test_x_frame_options_is_sameorigin_not_deny():
    assert X_FRAME_OPTIONS_VALUE == "SAMEORIGIN"
