import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from atlas import exchange as x


def base(**kw):
    doc = {
        "schema": x.SCHEMA, "id": "pack-a", "version": "1.0.0",
        "kind": "crew", "api_compatibility": "^1.0.0",
        "units": {"Human": {"unit": 90, "support": 450, "daily": 4}},
        "license": "cc0", "attribution": "me", "provenance": "local",
        "dependencies": [], "permissions": {},
        "test_fixture": {}, "data": {},
    }
    doc.update(kw)
    return doc


# --- manifest --------------------------------------------------------------
def test_manifest_valid_and_sha():
    m = x.validate_manifest(base())
    assert m.sha256 == m.digest()
    doc = base(sha256=m.sha256)
    assert x.validate_manifest(doc).sha256 == m.sha256
    assert not x.verify_sha256(m.to_json(), "0" * 64)


def test_manifest_missing_fields():
    d = base()
    del d["license"]
    with pytest.raises(x.ManifestError):
        x.validate_manifest(d)


def test_manifest_sha_mismatch():
    with pytest.raises(x.ManifestError):
        x.validate_manifest(base(sha256="a" * 64))


def test_semver_and_compat():
    assert x.parse_semver("1.2.3") == (1, 2, 3)
    with pytest.raises(x.ManifestError):
        x.parse_semver("1.2")
    assert x.compatible("1.4.0", "^1.2.0")
    assert not x.compatible("2.0.0", "^1.2.0")
    assert x.compatible("1.0.0", "1.0.0")


# --- permissions -----------------------------------------------------------
@pytest.mark.parametrize("kind", x.DENIED_KINDS)
def test_denied_permissions(kind):
    with pytest.raises(x.PermissionError_):
        x.validate_manifest(base(permissions={kind: True}))


def test_denied_permissions_forced_false():
    m = x.validate_manifest(base(permissions={"executable": False}))
    for kind in x.DENIED_KINDS:
        assert m.permissions[kind] is False


# --- no paths / eval -------------------------------------------------------
@pytest.mark.parametrize("bad", ["/etc/passwd", "../x", "~/x", "eval(x)",
                                 "http://evil", "git@host"])
def test_reject_paths_and_code(bad):
    with pytest.raises(x.ManifestError):
        x.validate_manifest(base(attribution=bad))


# --- fixture / mass math ---------------------------------------------------
def test_crew_fixture_math():
    profiles = x.load_crew_profiles()
    r = x.crew_fixture(profiles, {"Human": 2, "Robot": 1}, 10)
    assert r["per_role_mass"]["Human"] == 1080
    assert r["per_role_mass"]["Robot"] == 215
    assert r["dry_mass"] == 1295
    assert r["consumables"] == 81.0
    assert r["wet_mass"] == 1376.0


def test_example_pack_fixture_passes():
    m = x.validate_manifest(x.example_crew_pack_manifest())
    r = x.run_fixture(m)
    assert r["wet_mass"] > r["dry_mass"] > 0


def test_fixture_mismatch_detected():
    doc = x.example_crew_pack_manifest()
    doc["test_fixture"]["expected"]["wet_mass"] += 1
    doc.pop("sha256")
    m = x.validate_manifest(doc)
    with pytest.raises(x.ManifestError):
        x.run_fixture(m)


# --- store, immutability, deps --------------------------------------------
def test_immutable_versions():
    s = x.PackStore()
    s.insert(base())
    s.insert(base())
    with pytest.raises(x.ManifestError):
        s.insert(base(attribution="changed"))


def test_missing_dependency():
    s = x.PackStore()
    s.insert(base(dependencies=[{"id": "nope", "constraint": "^1.0.0"}]))
    with pytest.raises(x.DependencyError):
        s.resolve("pack-a", "1.0.0")


def test_dependency_cycle():
    s = x.PackStore()
    s.insert(base(id="pack-a", dependencies=[{"id": "pack-b", "constraint": "^1.0.0"}]))
    s.insert(base(id="pack-b", dependencies=[{"id": "pack-a", "constraint": "^1.0.0"}]))
    with pytest.raises(x.DependencyError):
        s.resolve("pack-a", "1.0.0")


def test_self_dependency():
    with pytest.raises(x.DependencyError):
        x.validate_manifest(base(dependencies=[{"id": "pack-a", "constraint": "1.0.0"}]))


def test_resolve_order():
    s = x.default_store()
    order = [m.id for m in s.resolve("crew-explorers", "1.0.0")]
    assert order == ["components-baseline", "crew-explorers"]


# --- review ----------------------------------------------------------------
def test_pending_default_and_approval():
    s = x.default_store()
    assert s.state("crew-explorers", "1.0.0") == "pending"
    assert s.current("crew-explorers") is None
    s.approve("crew-explorers", "1.0.0", "curator")
    assert s.current("crew-explorers") == "1.0.0"


def test_quarantine_requires_reason():
    s = x.default_store()
    with pytest.raises(x.ReviewError):
        s.quarantine("crew-explorers", "1.0.0", "curator", " ")
    s.quarantine("crew-explorers", "1.0.0", "curator", "bad data")
    assert s.state("crew-explorers", "1.0.0") == "quarantined"


def test_revoke_and_appeal_does_not_self_enable():
    s = x.default_store()
    s.approve("crew-explorers", "1.0.0", "curator")
    s.revoke("crew-explorers", "1.0.0", "curator", "cve")
    assert s.state("crew-explorers", "1.0.0") == "revoked"
    entry = s.appeal("crew-explorers", "1.0.0", "author", "please")
    assert entry["state_after"] == "revoked"
    assert s.state("crew-explorers", "1.0.0") == "revoked"
    assert s.current("crew-explorers") is None


# --- diff / rollback -------------------------------------------------------
def test_diff_and_rollback():
    s = x.PackStore()
    s.insert(base())
    s.insert(base(version="1.1.0", units={"Human": {"unit": 95, "support": 450, "daily": 4}}))
    d = s.diff("pack-a", "1.0.0", "1.1.0")
    assert "units" in d["changed_fields"] and d["changed"]
    s.approve("pack-a", "1.0.0", "c")
    s.approve("pack-a", "1.1.0", "c")
    assert s.current("pack-a") == "1.1.0"
    assert s.rollback("pack-a", "1.0.0", "c") == "1.0.0"
    assert s.reviews()[-1]["action"] == "rollback"


# --- scenario lock / recovery ---------------------------------------------
def test_lock_and_recover_missing():
    s = x.PackStore()
    s.insert(base())
    lock = x.ScenarioLock.build(s, "s1", {"pack-a": "1.0.0"})
    assert lock.verify()["ok"]
    snapshot = base()
    del s._packs["pack-a"]
    with pytest.raises(x.LockError):
        lock.verify()
    assert lock.recover({"pack-a": snapshot}) == {"pack-a": "1.0.0"}
    assert lock.verify()["ok"]


def test_recover_altered_rejects_untrusted():
    s = x.PackStore()
    s.insert(base())
    lock = x.ScenarioLock.build(s, "s1", {"pack-a": "1.0.0"})
    s._packs["pack-a"]["1.0.0"] = x.validate_manifest(base(attribution="evil"))
    with pytest.raises(x.LockError):
        lock.verify()
    with pytest.raises(x.LockError):
        lock.recover({"pack-a": base(attribution="evil")})
    lock.recover({"pack-a": base()})
    assert lock.verify()["ok"]


def test_recover_without_source_fails():
    s = x.PackStore()
    s.insert(base())
    lock = x.ScenarioLock.build(s, "s1", {"pack-a": "1.0.0"})
    del s._packs["pack-a"]
    with pytest.raises(x.LockError):
        lock.recover({})


# --- CLI -------------------------------------------------------------------
def test_cli_flow():
    cli = x.CuratorCLI()
    assert "crew-explorers" in cli.run(["list"])
    show = cli.run(["show", "crew-explorers", "1.0.0"])
    assert show["kind"] == "crew"
    assert cli.run(["test", "crew-explorers", "1.0.0"])["ok"]
    assert cli.run(["review", "approve", "crew-explorers", "1.0.0", "curator"])
    assert cli.run(["lock", "explorers", "crew-explorers@1.0.0"])["ok"]
    with pytest.raises(x.ExchangeError):
        cli.run(["bogus"])


def test_main_cli_exit_codes(capsys):
    assert x.main(["list"]) == 0
    assert x.main(["show", "nope", "1.0.0"]) == 2
    assert json.loads(capsys.readouterr().out.splitlines()[-1] or "{}") is not None


def test_crew_profiles_match_web():
    profiles = x.load_crew_profiles()
    assert profiles["Human"] == {"unit": 90, "support": 450, "daily": 4}
    assert profiles["Robot"]["unit"] == 180
    assert profiles["Probe"]["support"] == 5
    m = x.validate_manifest(x.example_crew_pack_manifest())
    for role, u in m.units.items():
        assert u == profiles[role]
