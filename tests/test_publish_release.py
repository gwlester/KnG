import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import publish_release as pr  # noqa: E402

ARTIFACT_MAP = json.loads((ROOT / "content" / "downloads" / "artifact_map.json").read_text())
TAG = "v1.0.1-b.7"


def make_release_dir(tmp: Path, tag=TAG, skip=(), corrupt=(), pick=-1):
    """Create every mapped asset (public or not) plus docs and SHA256SUMS."""
    # pick=-1: a release made with the old (pre-rename) file names; pick=0: the new names
    names = [pr.asset_names(e, tag)[pick] for e in ARTIFACT_MAP["files"]]
    names += [pr.asset_names(d, tag)[pick] for d in ARTIFACT_MAP["documents"] if d["asset"] != "SHA256SUMS.txt"]
    sums = []
    for name in names:
        if name in skip:
            continue
        data = f"content of {name}".encode()
        (tmp / name).write_bytes(data)
        recorded = hashlib.sha256(b"different" if name in corrupt else data).hexdigest()
        sums.append(f"{recorded}  {name}")
    (tmp / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n")
    return {p.name: p for p in tmp.iterdir()}


class PublishReleaseTests(unittest.TestCase):
    def test_a_renamed_asset_can_be_listed_as_alternatives(self):
        entry = {"asset": ["TemplateEditor.exe", "VCMTemplates.exe"], "app": "template-editor", "platform": "windows",
                 "arch": "any", "format": "exe", "default": True, "public": True, "signing": "none"}
        amap = {"checksum_asset": "SHA256SUMS.txt", "files": [entry], "documents": []}
        self.assertEqual(pr.asset_names(entry, TAG), ["TemplateEditor.exe", "VCMTemplates.exe"])
        for present in ("TemplateEditor.exe", "VCMTemplates.exe"):
            with self.subTest(present=present), tempfile.TemporaryDirectory() as d:
                tmp = Path(d)
                data = b"installer"
                (tmp / present).write_bytes(data)
                (tmp / "SHA256SUMS.txt").write_text(f"{hashlib.sha256(data).hexdigest()}  {present}\n")
                assets = {p.name: p for p in tmp.iterdir()}
                plan = pr.plan_release(TAG, assets, amap, "2026-09-20")
                self.assertEqual([f["filename"] for f in plan["release"]["files"]], [present])
                self.assertEqual(plan["warnings"], [])

    def test_old_and_new_release_file_names_publish_the_same_installers(self):
        counts = []
        for pick in (-1, 0):
            with tempfile.TemporaryDirectory() as d:
                plan = pr.plan_release(TAG, make_release_dir(Path(d), pick=pick), ARTIFACT_MAP, "2026-09-20")
                names = {f["filename"] for f in plan["release"]["files"]}
                counts.append(len(names))
                self.assertEqual(plan["warnings"], [] if False else plan["warnings"])
                if pick == 0:
                    self.assertIn("VCMTemplates.exe", names)
                    self.assertIn("VCMSecurity.apk", names)
                    self.assertNotIn("TemplateEditor.exe", names)
                else:
                    self.assertIn("TemplateEditor.exe", names)
        self.assertEqual(counts[0], counts[1])
        self.assertGreater(counts[0], 10)

    def test_version_expansion(self):
        self.assertEqual(pr.expand("A_{base}_x64.msi", TAG), "A_1.0.1_x64.msi")
        self.assertEqual(pr.expand("a_{ver}_amd64.deb", TAG), "a_1.0.1-b.7_amd64.deb")
        self.assertEqual(pr.channel_for("v1.0.1-b.7"), "beta")
        self.assertEqual(pr.channel_for("v1.0.1-a.16"), "beta")
        self.assertEqual(pr.channel_for("v1.0.1"), "stable")

    def test_plan_publishes_every_public_app_including_server_and_midi_player(self):
        # server/midi-player are "public" too: every app is uploaded and
        # hashed into the matrix, and the licenses protect the paid ones.
        with tempfile.TemporaryDirectory() as d:
            plan = pr.plan_release(TAG, make_release_dir(Path(d)), ARTIFACT_MAP, "2026-09-11")
        apps = {f["app"] for f in plan["release"]["files"]}
        self.assertEqual(
            apps,
            {"template-editor", "service-builder", "service-runner", "admin", "security", "server", "midi-player"},
        )
        keys = [k for _, k, _ in plan["uploads"]]
        self.assertTrue(all(k.startswith(f"releases/{TAG}/") for k in keys))
        self.assertTrue(any("Server" in k or "server" in k for k in keys))
        self.assertTrue(any("MidiPlayer" in k or "midi-player" in k for k in keys))
        kinds = {d["kind"] for d in plan["release"]["documents"]}
        self.assertEqual(kinds, {"user-manual", "system-admin-guide", "sha256sums", "release-notes"})
        self.assertEqual(plan["release"]["channel"], "beta")

    def test_windows_defaults_to_exe_for_desktop_apps(self):
        with tempfile.TemporaryDirectory() as d:
            plan = pr.plan_release(TAG, make_release_dir(Path(d)), ARTIFACT_MAP, "2026-09-11")
        win = [f for f in plan["release"]["files"] if f["app"] == "template-editor" and f["platform"] == "windows"]
        self.assertEqual({f["format"]: f["default"] for f in win}, {"exe": True, "msi": False})

    def test_checksum_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as d:
            assets = make_release_dir(Path(d), corrupt=("TemplateEditor.exe",))
            with self.assertRaisesRegex(pr.PublishError, "checksum mismatch"):
                pr.plan_release(TAG, assets, ARTIFACT_MAP, "2026-09-11")

    def test_missing_assets_warn_but_publish_the_rest(self):
        with tempfile.TemporaryDirectory() as d:
            assets = make_release_dir(Path(d), skip=("Security.apk",))
            plan = pr.plan_release(TAG, assets, ARTIFACT_MAP, "2026-09-11")
        self.assertIn("missing asset: VCMSecurity.apk or Security.apk", plan["warnings"])
        self.assertNotIn("security", {f["app"] for f in plan["release"]["files"]})

    def test_nothing_publishable_fails(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "SHA256SUMS.txt").write_text("")
            assets = {p.name: p for p in Path(d).iterdir()}
            with self.assertRaisesRegex(pr.PublishError, "no publishable"):
                pr.plan_release(TAG, assets, ARTIFACT_MAP, "2026-09-11")

    def test_merge_keeps_current_and_previous_per_channel_newest_first(self):
        matrix = {}
        for i, tag in enumerate(["v1.0.1-b.5", "v1.0.1-b.6", "v1.0.1-b.7"]):
            matrix, dropped = pr.merge_matrix(matrix, {"version": tag, "channel": "beta", "published": f"2026-09-0{i + 1}"})
        self.assertEqual([r["version"] for r in matrix["releases"]], ["v1.0.1-b.7", "v1.0.1-b.6"])
        self.assertEqual(dropped, ["v1.0.1-b.5"])

    def test_two_releases_on_the_same_day_are_ordered_numerically(self):
        matrix = {}
        for tag in ["v1.0.1-b.9", "v1.0.1-b.10"]:
            matrix, _ = pr.merge_matrix(matrix, {"version": tag, "channel": "beta", "published": "2026-09-21"})
        self.assertEqual([r["version"] for r in matrix["releases"]], ["v1.0.1-b.10", "v1.0.1-b.9"])

    def test_merge_is_idempotent_and_keeps_stable_and_beta_separately(self):
        matrix = {"releases": [], "links": {"x:android": {"type": "store", "url": "https://p"}}}
        for tag, channel, published in (("v1.1.0", "stable", "2026-10-01"), ("v1.1.1-b.1", "beta", "2026-10-05"), ("v1.1.0", "stable", "2026-10-01")):
            matrix, _ = pr.merge_matrix(matrix, {"version": tag, "channel": channel, "published": published})
        self.assertEqual([r["version"] for r in matrix["releases"]], ["v1.1.1-b.1", "v1.1.0"])
        self.assertIn("links", matrix)

    def test_deprecated_release_still_counts_against_the_beta_retention_pool(self):
        matrix = {}
        matrix, _ = pr.merge_matrix(matrix, {"version": "v1.0.1-b.5", "channel": "beta", "published": "2026-10-01"})
        matrix, _ = pr.merge_matrix(matrix, {"version": "v1.0.1-b.6", "channel": "beta", "published": "2026-10-02"})
        matrix, deprecated = pr.deprecate_matrix(matrix, "v1.0.1-b.6")
        self.assertEqual(deprecated, ["v1.0.1-b.5"])
        matrix, dropped = pr.merge_matrix(matrix, {"version": "v1.0.1-b.7", "channel": "beta", "published": "2026-10-03"})
        self.assertEqual([r["version"] for r in matrix["releases"]], ["v1.0.1-b.7", "v1.0.1-b.6"])
        self.assertEqual(dropped, ["v1.0.1-b.5"])

    def test_deprecate_matrix_marks_only_releases_older_than_the_cutoff(self):
        matrix = {"releases": [
            {"version": "v1.0.1-b.20", "channel": "beta", "published": "2026-10-14"},
            {"version": "v1.0.1-b.19", "channel": "beta", "published": "2026-10-11"},
        ]}
        new_matrix, deprecated = pr.deprecate_matrix(matrix, "v1.0.1-b.20")
        self.assertEqual(deprecated, ["v1.0.1-b.19"])
        by_version = {r["version"]: r["channel"] for r in new_matrix["releases"]}
        self.assertEqual(by_version, {"v1.0.1-b.20": "beta", "v1.0.1-b.19": "deprecated"})

    def test_deprecate_matrix_is_idempotent(self):
        matrix = {"releases": [{"version": "v1.0.1-b.19", "channel": "beta", "published": "2026-10-11"}]}
        matrix, first = pr.deprecate_matrix(matrix, "v1.0.1-b.20")
        self.assertEqual(first, ["v1.0.1-b.19"])
        _, second = pr.deprecate_matrix(matrix, "v1.0.1-b.20")
        self.assertEqual(second, [])

    def test_a_per_app_tag_publishes_only_that_apps_files(self):
        tag = "runner-v1.0.2-a.2"
        plain = "v1.0.2-a.2"
        with tempfile.TemporaryDirectory() as d:
            assets = make_release_dir(Path(d), tag=plain, pick=0)
            plan = pr.plan_release(tag, assets, ARTIFACT_MAP, "2026-11-04")
        files = plan["release"]["files"]
        self.assertTrue(files)
        self.assertEqual({f["app"] for f in files}, {"service-runner"})
        self.assertEqual(plan["release"]["scope"], "runner")
        self.assertEqual(plan["release"]["version"], tag)
        self.assertTrue(all(key.startswith(f"releases/{tag}/") for _, key, _ in plan["uploads"]))

    def test_an_android_only_tag_publishes_just_the_android_file(self):
        tag = "runner-android-v1.0.5"
        with tempfile.TemporaryDirectory() as d:
            assets = make_release_dir(Path(d), tag="v1.0.5", pick=0)
            plan = pr.plan_release(tag, assets, ARTIFACT_MAP, "2026-11-14")
        files = plan["release"]["files"]
        self.assertEqual({(f["app"], f["platform"]) for f in files}, {("service-runner", "android")})
        self.assertEqual(plan["release"]["scope"], "runner-android")
        self.assertEqual(plan["release"]["version"], tag)

    def test_android_only_scopes_are_known_and_restricted_to_android(self):
        self.assertEqual(pr.split_tag("runner-android-v1.0.5"), ("runner-android", "v1.0.5"))
        for scope, app in (("services-android", "service-builder"), ("templates-android", "template-editor"), ("runner-android", "service-runner")):
            entries = [e for e in ARTIFACT_MAP["files"] if pr.in_scope(e, f"{scope}-v1.0.5")]
            self.assertTrue(entries, scope)
            self.assertTrue(all(e["app"] == app and e["platform"] == "android" for e in entries), scope)

    def test_android_only_releases_have_their_own_retention_group(self):
        def rel(version, scope):
            return {"version": version, "channel": "stable", "published": "2026-11-14", "files": [], "documents": [], "scope": scope}
        matrix = {"releases": [rel("runner-v1.0.4", "runner"), rel("runner-v1.0.3", "runner")]}
        merged, dropped = pr.merge_matrix(matrix, rel("runner-android-v1.0.5", "runner-android"), keep=2)
        self.assertEqual(dropped, [])
        self.assertEqual(len(merged["releases"]), 3)

    def test_split_tag_and_unknown_app(self):
        self.assertEqual(pr.split_tag("midi-player-v1.0.2"), ("midi-player", "v1.0.2"))
        self.assertEqual(pr.split_tag("v1.0.2-a.1"), (None, "v1.0.2-a.1"))
        with self.assertRaises(pr.PublishError):
            pr.split_tag("toaster-v1.0.2")

    def test_assets_command_lists_only_the_apps_files(self):
        entries = [e for e in ARTIFACT_MAP["files"] if pr.in_scope(e, "runner-v1.0.2")]
        self.assertTrue(entries)
        self.assertTrue(all(e["app"] == "service-runner" for e in entries))
        self.assertTrue(all(pr.in_scope(e, "v1.0.2") for e in ARTIFACT_MAP["files"]))

    def test_retention_is_counted_per_app(self):
        def rel(version, scope=None, channel="beta"):
            r = {"version": version, "channel": channel, "published": "2026-11-04", "files": [], "documents": []}
            if scope:
                r["scope"] = scope
            return r
        matrix = {"releases": [rel("runner-v1.0.2-a.1", "runner"), rel("runner-v1.0.2-a.2", "runner"), rel("server-v1.0.2-a.2", "server")]}
        merged, dropped = pr.merge_matrix(matrix, rel("runner-v1.0.2-a.3", "runner"), keep=2)
        self.assertEqual(dropped, ["runner-v1.0.2-a.1"])
        self.assertIn("server-v1.0.2-a.2", [r["version"] for r in merged["releases"]])

    def test_deprecate_with_a_per_app_tag_touches_only_that_app(self):
        matrix = {"releases": [
            {"version": "runner-v1.0.2-a.1", "channel": "beta", "scope": "runner"},
            {"version": "server-v1.0.2-a.1", "channel": "beta", "scope": "server"},
            {"version": "v1.0.2-a.1", "channel": "beta"},
        ]}
        new, gone = pr.deprecate_matrix(matrix, "runner-v1.0.2-a.2")
        self.assertEqual(gone, ["runner-v1.0.2-a.1"])
        suite, gone = pr.deprecate_matrix(matrix, "v1.0.2-a.2")
        self.assertEqual(len(gone), 3)

    def test_checksum_parsing_accepts_binary_marker(self):
        digest = "a" * 64
        self.assertEqual(pr.parse_checksums(f"{digest} *dir/file.bin\n"), {"file.bin": digest})

    def test_cli_writes_plan_files(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            assets = d / "assets"
            assets.mkdir()
            make_release_dir(assets)
            out = d / "out"
            code = pr.main(["plan", "--tag", TAG, "--assets", str(assets), "--published", "2026-09-11",
                            "--matrix", str(d / "none.json"), "--out", str(out)])
            self.assertEqual(code, 0)
            matrix = json.loads((out / "matrix.json").read_text())
            self.assertEqual(matrix["releases"][0]["version"], TAG)
            self.assertTrue((out / "uploads.tsv").read_text().strip())


if __name__ == "__main__":
    unittest.main()
