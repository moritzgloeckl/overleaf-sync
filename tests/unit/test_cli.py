"""End-to-end CLI behaviour with a fake OverleafClient (no network)."""

import io
import zipfile

import pytest
from click.testing import CliRunner

from olsync import auth as olauth
from olsync import olsync as cli
from olsync import syncstate


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


class FakeClient:
    """Records calls; `remote` maps file names to bytes and is served as the project zip."""

    instances = []

    def __init__(self, cookie, csrf, base_url="https://www.overleaf.com"):
        self.cookie, self.csrf, self.base_url = cookie, csrf, base_url
        self.remote = dict(FakeClient.remote)
        self.uploaded, self.deleted = [], []
        FakeClient.instances.append(self)

    def all_projects(self):
        return [
            {"id": "p1", "name": "Thesis", "lastUpdated": "2026-01-02T10:00:00.000Z"},
            {"id": "p2", "name": "Paper", "lastUpdated": "2026-03-04T10:00:00.000Z"},
        ]

    def get_project(self, name):
        return next((p for p in self.all_projects() if p["name"] == name), None)

    def get_project_infos(self, project_id):
        return {"rootFolder": [{"_id": "root", "docs": [], "fileRefs": [], "folders": []}]}

    def download_project(self, project_id):
        return make_zip(self.remote)

    def upload_file(self, project_id, project_infos, name, size, file):
        self.uploaded.append((name, file.read()))
        return True

    def delete_file(self, project_id, project_infos, name):
        self.deleted.append(name)
        return True

    def download_pdf(self, project_id):
        return "output.pdf", b"%PDF-1.5"


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """A sync folder named like the project, with a valid auth file, and a fake client."""
    project_dir = tmp_path / "Thesis"
    project_dir.mkdir()
    olauth.save_auth(project_dir / ".olauth", {"overleaf_session2": "s"}, "c", "https://www.overleaf.com")
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(cli, "OverleafClient", FakeClient)
    FakeClient.instances = []
    FakeClient.remote = {}
    return project_dir


def run(*args, input=None):
    return CliRunner().invoke(cli.main, list(args), input=input, catch_exceptions=False)


def test_missing_auth_file_is_reported(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(cli.main, [])
    assert result.exit_code != 0
    assert "not found" in result.output and "ols login" in result.output


def test_auth_file_is_passed_to_client(workdir):
    run("-r")
    assert FakeClient.instances[0].cookie == {"overleaf_session2": "s"}
    assert FakeClient.instances[0].csrf == "c"


def test_list_prints_projects_newest_first(workdir):
    result = run("list")
    assert result.output.index("Paper") < result.output.index("Thesis")


def test_remote_only_creates_missing_local_files(workdir):
    FakeClient.remote = {"main.tex": b"remote", "chapters/intro.tex": b"intro"}
    run("-r")
    assert (workdir / "main.tex").read_bytes() == b"remote"
    assert (workdir / "chapters" / "intro.tex").read_bytes() == b"intro"


def test_local_only_uploads_new_local_files(workdir):
    (workdir / "main.tex").write_bytes(b"local")
    run("-l")
    assert FakeClient.instances[0].uploaded == [("main.tex", b"local")]


def test_local_only_offers_to_delete_remote_files_missing_locally(workdir):
    FakeClient.remote = {"gone.tex": b"x"}
    run("-l", input="d\n")
    assert FakeClient.instances[0].deleted == ["gone.tex"]


def test_two_way_sync_never_offers_deletions(workdir):
    FakeClient.remote = {"remote_only.tex": b"r"}
    (workdir / "local_only.tex").write_bytes(b"l")
    run()
    assert (workdir / "remote_only.tex").read_bytes() == b"r"
    assert FakeClient.instances[0].uploaded == [("local_only.tex", b"l")]
    assert FakeClient.instances[0].deleted == []


def test_olignore_excludes_local_files_from_upload(workdir):
    (workdir / ".olignore").write_text("*.log\n")
    (workdir / "main.tex").write_bytes(b"x")
    (workdir / "main.log").write_bytes(b"x")
    run("-l")
    assert [name for name, _ in FakeClient.instances[0].uploaded] == ["main.tex"]


@pytest.mark.parametrize("mode", [["-l"], ["-r"], []], ids=["local-only", "remote-only", "two-way"])
def test_olignore_notice_is_printed_once(workdir, mode):
    # #60: olignore_keep_list ran (and printed its notice) once per remote file
    (workdir / ".olignore").write_text("*.log\n")
    FakeClient.remote = {f"f{i}.tex": b"x" for i in range(5)}
    for i in range(5):
        (workdir / f"f{i}.tex").write_bytes(b"x")
    result = run(*mode)
    assert result.output.count(".olignore: using") == 1


@pytest.mark.parametrize("mode", [["-r"], []], ids=["remote-only", "two-way"])
def test_olignore_excludes_remote_files_from_download(workdir, mode):
    # #72: .olignore applies to both sides
    (workdir / ".olignore").write_text("*.log\n")
    FakeClient.remote = {"main.tex": b"x", "notes.log": b"x"}
    run(*mode)
    assert (workdir / "main.tex").exists()
    assert not (workdir / "notes.log").exists()


def test_olignore_selects_a_single_file_in_two_way_sync(workdir):
    (workdir / ".olignore").write_text("*\n!main.tex\n")
    FakeClient.remote = {"main.tex": b"x", "chapters/intro.tex": b"x"}
    (workdir / "local.tex").write_bytes(b"x")
    run()
    assert (workdir / "main.tex").exists()
    assert not (workdir / "chapters").exists()
    assert FakeClient.instances[0].uploaded == []


def test_two_way_sync_leaves_ignored_files_that_differ_alone(workdir):
    (workdir / ".olignore").write_text("*.log\n")
    FakeClient.remote = {"main.log": b"remote"}
    (workdir / "main.log").write_bytes(b"local")
    result = run()
    assert "Conflict" not in result.output
    assert (workdir / "main.log").read_bytes() == b"local"
    assert FakeClient.instances[0].uploaded == []


def test_local_only_does_not_offer_to_delete_ignored_remote_files(workdir):
    (workdir / ".olignore").write_text("*.log\n")
    FakeClient.remote = {"notes.log": b"x", "gone.tex": b"x"}
    run("-l", input="d\nd\n")
    assert FakeClient.instances[0].deleted == ["gone.tex"]


def test_sync_history_of_ignored_files_is_kept(workdir):
    FakeClient.remote = {"main.log": b"v1"}
    run()
    (workdir / ".olignore").write_text("*.log\n")
    run()
    (workdir / ".olignore").unlink()
    FakeClient.remote = {"main.log": b"v2"}
    result = run()
    # Only the remote side changed since the recorded sync: no conflict
    assert "Conflict" not in result.output
    assert (workdir / "main.log").read_bytes() == b"v2"


def sync_state():
    return syncstate.load_state(".", "https://www.overleaf.com", "p1")


@pytest.mark.parametrize("mode", [["-r"], ["-l"], []], ids=["remote-only", "local-only", "two-way"])
def test_ignored_files_get_no_new_sync_history(workdir, mode):
    (workdir / ".olignore").write_text("*.log\n")
    FakeClient.remote = {"main.log": b"x"}
    (workdir / "main.log").write_bytes(b"x")
    run(*mode)
    assert "main.log" not in sync_state()


@pytest.mark.parametrize("mode", [["-r"], ["-l"], []], ids=["remote-only", "local-only", "two-way"])
def test_history_of_ignored_files_is_dropped_once_gone_on_both_sides(workdir, mode):
    FakeClient.remote = {"main.log": b"x"}
    run()
    assert "main.log" in sync_state()
    (workdir / ".olignore").write_text("*.log\n")
    (workdir / "main.log").unlink()
    FakeClient.remote = {}
    run(*mode)
    assert "main.log" not in sync_state()


@pytest.mark.parametrize("mode", [["-r"], ["-l"], []], ids=["remote-only", "local-only", "two-way"])
def test_history_of_ignored_files_is_kept_while_on_one_side(workdir, mode):
    FakeClient.remote = {"main.log": b"v1"}
    run()
    recorded = sync_state()["main.log"]
    (workdir / ".olignore").write_text("*.log\n")
    (workdir / "main.log").write_bytes(b"local edit")
    FakeClient.remote = {}
    run(*mode)
    assert sync_state()["main.log"] == recorded


def test_remote_and_local_only_sees_the_local_changes_of_the_remote_pass(workdir):
    # The -l pass must list the local files after the -r pass: here -r deletes old.tex and downloads new.tex
    FakeClient.remote = {"new.tex": b"x"}
    (workdir / "old.tex").write_bytes(b"x")
    result = CliRunner().invoke(cli.main, ["-r", "-l"], input="d\n")
    assert result.exit_code == 0, result.output
    assert not (workdir / "old.tex").exists()
    assert FakeClient.instances[0].uploaded == []
    assert FakeClient.instances[0].deleted == []


@pytest.mark.parametrize("mode", [["-r"], []], ids=["remote-only", "two-way"])
def test_olignore_matches_folders_whose_case_differs_on_overleaf(workdir, mode):
    # Overleaf (and macOS / Windows disks) treat Chapters/ and chapters/ as the same folder
    (workdir / ".olignore").write_text("chapters/*\n")
    (workdir / "chapters").mkdir()
    (workdir / "chapters" / "intro.tex").write_bytes(b"local")
    FakeClient.remote = {"Chapters/intro.tex": b"remote"}
    result = CliRunner().invoke(cli.main, mode)
    assert result.exit_code == 0, result.output
    assert "Conflict" not in result.output
    assert [p.read_bytes() for p in workdir.rglob("*.tex")] == [b"local"]


@pytest.mark.parametrize("mode", [["-r"], ["-l"], []], ids=["remote-only", "local-only", "two-way"])
def test_ignored_remote_files_are_listed(workdir, mode):
    (workdir / ".olignore").write_text("*.pdf\n")
    FakeClient.remote = {"main.tex": b"x", "figures/plot.pdf": b"x"}
    (workdir / "main.tex").write_bytes(b"x")
    result = run(*mode)
    assert "excluded by .olignore" in result.output
    assert "\tfigures/plot.pdf" in result.output


def test_project_name_option_overrides_folder_name(workdir):
    result = run("-r", "-n", "Paper")
    assert result.exit_code == 0


def test_unknown_project_fails_cleanly(workdir):
    result = CliRunner().invoke(cli.main, ["-r", "-n", "Nope"])
    assert result.exit_code != 0
    assert "Project could not be queried" in result.output


def test_download_writes_pdf_to_download_path(workdir, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    run("download", "--download-path", str(out))
    assert (out / "output.pdf").read_bytes() == b"%PDF-1.5"
