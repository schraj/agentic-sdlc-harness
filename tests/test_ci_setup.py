import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills" / "ci-pipeline" / "scripts" / "ci_setup.py"
ARGS = ["--backend-solution", "backend/App.slnx", "--backend-project", "backend/src/App/App.csproj",
        "--frontend-dir", "web", "--frontend-dist", "web/dist/app"]


def run(repo, *a):
    return subprocess.run([sys.executable, str(TOOL), *a, "--repo", str(repo)], capture_output=True, text=True)


def make_app(repo: Path):
    (repo / "backend/src/App").mkdir(parents=True)
    (repo / "backend/App.slnx").write_text("<Solution/>")
    (repo / "backend/src/App/App.csproj").write_text("<Project/>")
    (repo / "backend/tests/App.Tests").mkdir(parents=True)
    (repo / "backend/tests/App.Tests/App.Tests.csproj").write_text(
        '<Project><ItemGroup><PackageReference Include="Microsoft.NET.Test.Sdk" /></ItemGroup></Project>')
    (repo / "web").mkdir()
    (repo / "web/package.json").write_text(json.dumps({"scripts": {"build": "ng build", "test": "vitest"}}))


def test_install_renders_vendors_and_keeps_existing(tmp_path):
    make_app(tmp_path)
    r = run(tmp_path, "install", *ARGS, "--pm", "bun", "--requirements", "requirements/requirements.json")
    assert r.returncode == 0, r.stderr
    wf = (tmp_path / ".github/workflows/ci.yml").read_text()
    assert "__" not in wf.replace("__PROCESS", "")
    assert "bun install --frozen-lockfile" in wf and "oven-sh/setup-bun" in wf and "bun run test:ci" in wf
    assert "--project new --reporter list,junit --pass-with-no-tests" in wf
    assert "BACKEND_SOLUTION: backend/App.slnx" in wf and "--requirements ${{ github.workspace }}/requirements/" in wf
    for f in ("actions/evidence-gate/action.yml", "skills/contract/scripts/evidence_gate.py",
              "skills/parity-e2e/scripts/parity.py", "VERSION"):
        assert (tmp_path / ".agentic" / f).is_file(), f
    assert (tmp_path / "ci/start-app.sh").stat().st_mode & 0o111
    (tmp_path / "ci/start-app.sh").write_text("#!/bin/sh\necho mine\n")
    run(tmp_path, "install", *ARGS)
    assert (tmp_path / "ci/start-app.sh").read_text() == "#!/bin/sh\necho mine\n"
    assert "bun" in (tmp_path / ".github/workflows/ci.yml").read_text()     # kept without --force


def test_npm_default(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    wf = (tmp_path / ".github/workflows/ci.yml").read_text()
    assert "npm ci" in wf and "setup-bun" not in wf


def test_check_reports_what_is_missing(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    out = run(tmp_path, "check").stdout
    assert "ci/start-app.sh is still the stub" in out and "error:" in out
    assert "App.Tests.csproj: test project without JunitXml.TestLogger" in out
    assert "no test:ci script" in out
    (tmp_path / "ci/start-app.sh").write_text("#!/bin/sh\n")
    (tmp_path / "backend/Directory.Packages.props").write_text('<PackageVersion Include="JunitXml.TestLogger" />')
    pkg = tmp_path / "web/package.json"
    pkg.write_text(json.dumps({"scripts": {"build": "x", "test": "y", "test:ci": "z"}}))
    r = run(tmp_path, "check")
    assert "error:" not in r.stdout, r.stdout
    assert "legacy-up.sh is still the stub" in r.stdout          # a note, not an error
    pkg.write_text(json.dumps({"scripts": {"build": "x", "test:ci": "ng test --output-file=$JUNIT_OUTPUT"}}))
    assert "quote $JUNIT_OUTPUT" in run(tmp_path, "check").stdout
    pkg.write_text(json.dumps({"scripts": {"build": "x", "test:ci": 'ng test --output-file="${JUNIT_OUTPUT:-r.xml}"'}}))
    assert "error:" not in run(tmp_path, "check").stdout


def test_check_flags_placeholders_and_bad_paths(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    wf = tmp_path / ".github/workflows/ci.yml"
    wf.write_text(wf.read_text().replace("backend/App.slnx", "nope/App.slnx") + "\n# __LEFT_OVER__\n")
    out = run(tmp_path, "check").stdout
    assert "BACKEND_SOLUTION=nope/App.slnx does not exist" in out and "__LEFT_OVER__" in out


def test_local_legacy_action_replaces_the_hook(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    (tmp_path / ".github/actions/legacy-up").mkdir(parents=True)
    (tmp_path / ".github/actions/legacy-up/action.yml").write_text("runs: {using: composite, steps: []}")
    assert "legacy-up.sh" not in run(tmp_path, "check").stdout
    assert "hashFiles('.github/actions/legacy-up/action.yml')" in (tmp_path / ".github/workflows/ci.yml").read_text()


def test_install_alone_names_the_missing_skills(tmp_path):
    alone = tmp_path / "skills" / "ci-pipeline"
    shutil.copytree(TOOL.parents[1], alone)
    make_app(tmp_path / "app")
    r = subprocess.run([sys.executable, str(alone / "scripts/ci_setup.py"), "install", *ARGS, "--repo", str(tmp_path / "app")],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "contract, parity-e2e" in r.stderr
    assert not (tmp_path / "app/.github").exists() and not (tmp_path / "app/.agentic").exists()
