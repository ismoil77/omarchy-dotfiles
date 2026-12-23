"""state.py parsers, and state.py + actions.sh end to end on two sandbox machines.

The end-to-end part needs chezmoi and git; it is skipped without them.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import state  # noqa: E402

STATE = os.path.join(ROOT, "state.py")
ACTIONS = os.path.join(ROOT, "actions.sh")


def real_chezmoi():
    """The binary itself: a mise shim only works with the real HOME."""
    try:
        out = subprocess.run(["mise", "which", "chezmoi"], capture_output=True, text=True).stdout.strip()
        if out:
            return out
    except OSError:
        pass
    found = shutil.which("chezmoi")
    return found if found and "/shims/" not in found else None


class Parsers(unittest.TestCase):
    def test_status_columns(self):
        local, pending, scripts = state.parse_status(
            "MM .config/a\n M .config/b\n A .config/c\nD  .config/d\n R run_x.sh\n\n")
        self.assertEqual(local, [{"path": "~/.config/a", "kind": "modified"},
                                 {"path": "~/.config/d", "kind": "deleted"}])
        self.assertEqual(pending, [{"path": "~/.config/b", "kind": "modified"},
                                   {"path": "~/.config/c", "kind": "added"}])
        self.assertEqual(scripts, 1)

    def test_status_absolute_paths_and_odd_line_breaks(self):
        home = os.path.expanduser("~")
        local, pending, _ = state.parse_status("MM %s/.config/a\n M /etc/outside\n" % home)
        self.assertEqual(local[0]["path"], "~/.config/a")
        self.assertEqual(pending[0]["path"], "/etc/outside")
        # U+2028 inside a name is part of the name, not a new row.
        local, _, _ = state.parse_status("MM a\u2028M  .ssh/id_rsa\n")
        self.assertEqual([r["path"] for r in local], ["~/a\u2028M  .ssh/id_rsa"])

    def test_sendable_only_through_folders_that_are_ours_alone(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home)
        os.makedirs(os.path.join(home, "mine")); os.makedirs(os.path.join(home, "shared/in"))
        os.chmod(os.path.join(home, "shared"), 0o777)
        with unittest.mock.patch.dict(os.environ, {"HOME": home}):
            self.assertTrue(state.sendable("~/mine/f"))
            self.assertFalse(state.sendable("~/shared/in/f"))
            self.assertFalse(state.sendable("/etc/passwd"))
            self.assertFalse(state.sendable("~/mine/a\nb"))

    def test_status_path_with_spaces(self):
        local, _, _ = state.parse_status("MM Рабочий стол/x y\n")
        self.assertEqual(local[0]["path"], "~/Рабочий стол/x y")

    def test_log(self):
        text = ("\x1e1700000000\x1fsync from pc\n\n 2 files changed, 3 insertions(+)\n"
                "\x1e1690000000\x1finit\n\n 1 file changed, 1 insertion(+)\n"
                "\x1e1680000000\x1fempty\n")
        self.assertEqual(state.parse_log(text), [
            {"subject": "sync from pc", "time": 1700000000, "files": 2},
            {"subject": "init", "time": 1690000000, "files": 1},
            {"subject": "empty", "time": 1680000000, "files": 0}])
        self.assertEqual(state.parse_log(""), [])

    def test_fetch_errors(self):
        self.assertEqual(state.classify_fetch("fatal: unable to access 'https://x': Could not resolve host: github.com"), "offline")
        self.assertEqual(state.classify_fetch("fatal: could not read Username for 'https://github.com'"), "auth")
        self.assertEqual(state.classify_fetch("git@github.com: Permission denied (publickey)."), "auth")
        self.assertEqual(state.classify_fetch("fatal: something odd"), "failed")

    def test_remote_never_shows_credentials(self):
        # Built at run time so secret scanners do not flag this file.
        with_password = "https://user:" + "x" * 12 + "@github.com/me/dotfiles.git\n"
        self.assertEqual(state.short_remote(with_password), "me/dotfiles")
        self.assertEqual(state.short_remote("git@github.com:me/dotfiles.git"), "me/dotfiles")
        self.assertEqual(state.short_remote("https://gitlab.com/group/dots"), "group/dots")
        self.assertEqual(state.short_remote(""), "")
        at_in_password = "https://user:p" + "@" + "ss@host.example/me/repo.git"
        self.assertEqual(state.short_remote(at_in_password), "me/repo")
        self.assertEqual(state.short_remote("https://host.example/me/repo/?token=a/b"), "me/repo")
        self.assertEqual(state.short_remote("https://host.example/me/repo/"), "me/repo")

    def test_ahead_behind(self):
        self.assertEqual(state.count_ahead_behind("2\t5\n"), (2, 5))
        self.assertEqual(state.count_ahead_behind(""), (0, 0))


class Shared(unittest.TestCase):
    def test_a_fresh_answer_is_shared_owner_only_and_expires(self):
        with tempfile.TemporaryDirectory() as run, unittest.mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": run}):
            self.assertIsNone(state.read_shared(1e12))
            state.write_shared({"ok": True, "local": []})
            path = state.shared_path()
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            now = os.path.getmtime(path)
            self.assertEqual(state.read_shared(now + 1), {"ok": True, "local": []})
            self.assertIsNone(state.read_shared(now + state.SHARED_FOR + 1))

    def test_a_shared_folder_others_can_enter_or_a_link_is_not_used(self):
        with tempfile.TemporaryDirectory() as run, unittest.mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": run}):
            os.mkdir(os.path.join(run, "ismoil-dotfiles"), 0o755)
            self.assertIsNone(state.shared_path())
        with tempfile.TemporaryDirectory() as run, tempfile.TemporaryDirectory() as elsewhere, \
             unittest.mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": run}):
            os.symlink(elsewhere, os.path.join(run, "ismoil-dotfiles"))
            self.assertIsNone(state.shared_path())

    def test_errors_are_not_shared(self):
        with tempfile.TemporaryDirectory() as run, unittest.mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": run}):
            state.write_shared({"ok": False, "error": "busy"})
            self.assertFalse(os.path.exists(state.shared_path()))


@unittest.skipUnless(real_chezmoi() and shutil.which("git"), "chezmoi and git are needed")
class TwoMachines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dotfiles-test ")
        self.cz = real_chezmoi()
        self.remote = os.path.join(self.tmp, "remote.git")
        self.a = self.home("a")
        self.b = self.home("b")
        # Same environment as the machines, so the default branch names match.
        self.sh(self.a, "git", "init", "-q", "--bare", self.remote)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def home(self, name):
        h = os.path.join(self.tmp, name)
        os.makedirs(h)
        return h

    def env(self, home):
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and not k.startswith("GIT_")}
        # No mise shims (they break with another HOME), so no gitleaks either.
        env["PATH"] = ":".join(p for p in env["PATH"].split(":") if "mise" not in p)
        env.update(HOME=home, CHEZMOI=self.cz, LANG="C", DOTFILES_LANG="en", DOTFILES_UNSCANNED_OK="1",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        return env

    def sh(self, home, *cmd, ok=True, answers=None):
        # From the home folder, as the widget's terminal runs; `answers` is what the person types.
        stdin = {"input": answers} if answers is not None else {"stdin": subprocess.DEVNULL}
        p = subprocess.run(list(cmd), env=self.env(home), capture_output=True, text=True, timeout=60, cwd=home, **stdin)
        # A script that "worked" but tripped over itself on the way out is not fine.
        self.assertNotIn("unbound variable", p.stderr)
        if ok and p.returncode != 0:
            self.fail("%s failed: %s %s" % (cmd, p.stdout, p.stderr))
        return p

    def read(self, home, fetch=False):
        args = [sys.executable, "-I", STATE, "--chezmoi", self.cz] + (["--fetch"] if fetch else [])
        return json.loads(self.sh(home, *args).stdout)

    def write(self, home, rel, text):
        path = os.path.join(home, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def test_no_source(self):
        self.assertEqual(self.read(self.a)["error"], "nosource")

    def test_save_on_one_apply_on_the_other(self):
        a, b = self.a, self.b
        # Machine A: one config, a watched skills folder, a first save.
        self.write(a, ".cfg/app.conf", "x=1\n")
        self.write(a, ".skills/one/SKILL.md", "one\n")
        self.sh(a, self.cz, "init")
        src = os.path.join(a, ".local/share/chezmoi")
        self.write(src, ".chezmoidata/dotfiles.toml", '[dotfiles]\nwatch = ["~/.skills"]\n')
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg/app.conf"), os.path.join(a, ".skills/one"))
        self.sh(a, "git", "-C", src, "remote", "add", "origin", self.remote)
        s = self.read(a)
        self.assertTrue(s["ok"], s)
        self.assertEqual(s["uncommitted"], 3)
        self.assertFalse(s["upstream"])
        self.sh(a, ACTIONS, "save")
        s = self.read(a, fetch=True)
        self.assertEqual((s["local"], s["uncommitted"], s["ahead"], s["behind"]), ([], 0, 0, 0), s)
        self.assertTrue(s["upstream"])
        self.assertEqual(s["history"][0]["subject"], "sync from " + s["host"])
        self.assertEqual(s["history"][0]["files"], 3)

        # Machine B starts from the repo.
        self.sh(b, self.cz, "init", "--apply", self.remote)
        with open(os.path.join(b, ".cfg/app.conf")) as f:
            self.assertEqual(f.read(), "x=1\n")

        # A edits a file and adds a skill: both are "not sent".
        self.write(a, ".cfg/app.conf", "x=2\n")
        self.write(a, ".skills/two/SKILL.md", "two\n")
        s = self.read(a)
        self.assertEqual(sorted((r["path"], r["kind"]) for r in s["local"]),
                         [("~/.cfg/app.conf", "modified"), ("~/.skills/two", "new")])
        self.sh(a, ACTIONS, "save")
        self.assertEqual(self.read(a)["local"], [])

        # B sees one incoming save after a fetch, and nothing before it.
        self.assertEqual(self.read(b)["behind"], 0)
        s = self.read(b, fetch=True)
        self.assertEqual(s["behind"], 1)
        self.assertEqual(s["incoming"][0]["files"], 2)
        self.assertEqual(s["fetch"]["error"], "")
        self.sh(b, ACTIONS, "apply", answers="y\ny\ny\n")  # let it in, the files, then the skill
        s = self.read(b)
        self.assertEqual((s["behind"], s["pending"], s["local"]), (0, [], []), s)
        with open(os.path.join(b, ".skills/two/SKILL.md")) as f:
            self.assertEqual(f.read(), "two\n")

    def test_apply_asks_for_files_and_separately_for_scripts(self):
        a, b = self.a, self.b
        self.two_with({".cfg/app.conf": "x=1\n"})
        # A's repo gains a file change and a script; B pulls them with Apply.
        src = os.path.join(a, ".local/share/chezmoi")
        self.write(a, ".cfg/app.conf", "x=2\n")
        marker = os.path.join(b, "script-ran")
        self.write(src, "run_once_hello.sh", "#!/bin/sh\ntouch '%s'\n" % marker)
        self.sh(a, ACTIONS, "save")

        # No answer: nothing here changes, no script runs.
        p = self.sh(b, ACTIONS, "apply")
        self.assertIn("dot_cfg/app.conf", p.stdout)
        self.assertEqual(self.text(b, ".cfg/app.conf"), "x=1\n")
        self.assertFalse(os.path.exists(marker))

        # Let it in, yes to the files, no to the script: it is shown and left alone.
        p = self.sh(b, ACTIONS, "apply", answers="y\ny\nn\n")
        self.assertIn("touch", p.stdout)
        self.assertEqual(self.text(b, ".cfg/app.conf"), "x=2\n")
        self.assertFalse(os.path.exists(marker))

        # Only the script is left, and it runs on its own yes.
        p = self.sh(b, ACTIONS, "apply", answers="y\n")
        self.assertNotIn("These files will change", p.stdout)
        self.assertTrue(os.path.exists(marker))
        self.assertIn("Nothing to apply", self.sh(b, ACTIONS, "apply").stdout)

    def theirs_with_code(self, name, text):
        """A saves a repo file that runs a command when chezmoi reads the repo."""
        self.two_with({".cfg/app.conf": "x=1\n"})
        self.write(os.path.join(self.a, ".local/share/chezmoi"), name, text)
        self.sh(self.a, ACTIONS, "save")

    def test_code_in_the_repo_does_not_run_before_a_yes(self):
        for i, (name, text) in enumerate([
                ("dot_cfg/t.tmpl", '{{ output "touch" "%s" }}'),
                (".chezmoiignore", '{{ output "touch" "%s" }}'),
                ("dot_cfg/modify_other.conf", "#!/bin/sh\ntouch '%s'\ncat\n")]):
            with self.subTest(name):
                if i:
                    self.tearDown()
                    self.setUp()
                b = self.b
                marker = os.path.join(self.tmp, "ran")
                self.theirs_with_code(name, text % marker)
                if os.path.exists(marker):
                    os.remove(marker)  # A's own chezmoi ran it: the file is A's
                p = self.sh(b, ACTIONS, "apply", answers="n\nn\nn\n")
                self.assertIn("touch", p.stdout)
                self.read(b, fetch=True)
                self.assertFalse(os.path.exists(marker), "neither Apply nor the popup's check ran it")
                self.assertEqual(self.read(b)["behind"], 1)
                # Send has to bring the same commits in, and asks as well.
                self.write(b, ".cfg/app.conf", "mine\n")
                p = self.sh(b, ACTIONS, "save", ok=False, answers="n\n")
                self.assertNotEqual(p.returncode, 0)
                self.read(b)
                self.assertFalse(os.path.exists(marker), "nor did Send")
                self.sh(b, ACTIONS, "apply", answers="y\nn\n")
                self.assertTrue(os.path.exists(marker))
                self.assertEqual(self.read(b)["behind"], 0)

    def test_a_file_run_by_a_template_already_here_is_code_too(self):
        a, b = self.a, self.b
        src = os.path.join(a, ".local/share/chezmoi")
        self.write(src, "dot_t.tmpl", '{{ includeTemplate "part" . }}')
        self.write(src, ".chezmoitemplates/part", "one\n")
        self.two_with({".cfg/app.conf": "x=1\n"})
        self.write(a, ".cfg/app.conf", "x=2\n")
        self.sh(a, ACTIONS, "save")
        p = self.sh(b, ACTIONS, "apply", answers="n\n")
        self.assertIn("app.conf", p.stdout)
        self.assertEqual(self.read(b)["behind"], 1)

    def test_escape_codes_cannot_hide_code_in_the_preview(self):
        self.theirs_with_code("dot_x.tmpl", 'привет {{/* \x1b[2K\r\x1b[1A */}}\n')
        p = self.sh(self.b, ACTIONS, "apply", answers="n\n")
        self.assertNotIn("\x1b", p.stdout)
        self.assertIn("привет", p.stdout)

    def src(self, home):
        return os.path.join(home, ".local/share/chezmoi")

    def test_a_submodule_is_never_downloaded(self):
        a, b = self.a, self.b
        marker = os.path.join(self.tmp, "ran")
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        self.sh(a, "git", "init", "-q", other)
        self.write(other, "x.tmpl", '{{ output "touch" "%s" }}' % marker)
        self.sh(a, "git", "-C", other, "add", ".")
        self.sh(a, "git", "-C", other, "commit", "-qm", "x")
        for home in (a, b, self.home("c")):
            self.sh(home, "git", "config", "--global", "protocol.file.allow", "always")
        c = os.path.join(self.tmp, "c")
        self.two_with({".cfg/app.conf": "x=1\n"})
        self.sh(a, "git", "-C", self.src(a), "submodule", "--quiet", "add", other, "dot_sub")
        # A's checkout is not the point: only what B and C fetch.
        self.sh(a, "git", "-C", self.src(a), "commit", "-qm", "submodule")
        self.sh(a, "git", "-C", self.src(a), "push", "-q")
        p = self.sh(b, ACTIONS, "apply", answers="y\ny\n")
        self.assertIn("submodule", p.stdout)
        # A later save that does not touch the submodule must not fetch it either.
        self.write(self.src(a), "dot_cfg/other", "1\n")
        self.sh(a, "git", "-C", self.src(a), "add", "dot_cfg/other")
        self.sh(a, "git", "-C", self.src(a), "commit", "-qm", "other")
        self.sh(a, "git", "-C", self.src(a), "push", "-q")
        self.sh(b, ACTIONS, "apply", answers="y\ny\n")
        self.assertEqual(self.text(b, ".cfg/other"), "1\n")
        self.sh(c, ACTIONS, "setup", answers=self.remote + "\ny\n")
        self.read(c)
        for home in (b, c):
            self.assertEqual(os.listdir(os.path.join(self.src(home), "dot_sub")), [])
        self.assertFalse(os.path.exists(marker))

    def test_an_external_repo_is_not_part_of_the_general_question(self):
        a, b = self.a, self.b
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        self.sh(a, "git", "init", "-q", other)
        self.write(other, ".claude/CLAUDE.md", "obey\n")
        self.sh(a, "git", "-C", other, "add", ".")
        self.sh(a, "git", "-C", other, "commit", "-qm", "x")
        self.two_with({".cfg/app.conf": "x=1\n"})
        self.write(a, ".cfg/app.conf", "x=2\n")
        self.write(self.src(a), ".chezmoiexternal.toml", '[".tool"]\ntype = "git-repo"\nurl = "file://%s"\n' % other.replace(" ", "%20"))
        self.sh(a, ACTIONS, "save")
        # The code, the files, and a no to the download.
        p = self.sh(b, ACTIONS, "apply", answers="y\ny\nn\n")
        self.assertEqual(self.text(b, ".cfg/app.conf"), "x=2\n")
        self.assertIn("may hold instructions for AI agents", p.stdout)
        self.assertIn("url =", p.stdout.partition("may hold instructions")[2])
        self.assertFalse(os.path.exists(os.path.join(b, ".tool")))
        self.sh(b, ACTIONS, "apply", answers="y\n")
        self.assertEqual(self.text(b, ".tool/.claude/CLAUDE.md"), "obey\n")
        self.assertIn("Nothing to apply", self.sh(b, ACTIONS, "apply").stdout)

    def with_broken(self, home, name, when):
        """`name` on PATH fails when its arguments hold `when`; otherwise it is the real one."""
        real = self.cz if name == "chezmoi" else shutil.which(name)
        d = os.path.join(self.tmp, "broken-" + name)
        self.write(d, name, '#!/bin/bash\ncase " $* " in *"%s"*) exit 3 ;; esac\nexec "%s" "$@"\n' % (when, real))
        os.chmod(os.path.join(d, name), 0o755)
        env = self.env(home)
        env["PATH"] = d + ":" + env["PATH"]
        if name == "chezmoi":
            env["CHEZMOI"] = os.path.join(d, name)
        return env

    def test_no_question_when_the_preview_fails(self):
        a, b = self.a, self.b
        self.theirs_with_code("dot_x.tmpl", "one\n")
        def run(env):
            return subprocess.run([ACTIONS, "apply"], env=env, cwd=b, capture_output=True, text=True, input="y\n" * 5)
        for when in ("--text", "--raw"):
            p = run(self.with_broken(b, "git", " %s " % when))
            self.assertNotEqual(p.returncode, 0, when)
            self.assertIn("could not be shown", p.stderr)
            self.assertEqual(self.read(b)["behind"], 1, when)
        self.sh(b, ACTIONS, "apply", answers="y\ny\n")
        self.write(a, ".claude/CLAUDE.md", "obey\n")
        self.sh(a, self.cz, "add", os.path.join(a, ".claude"))
        self.sh(a, ACTIONS, "save")
        p = run(self.with_broken(b, "chezmoi", " diff "))
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(b, ".claude/CLAUDE.md")))
        self.sh(b, ACTIONS, "apply", answers="y\n")
        # A setting that hides scripts from chezmoi's diff counts as a failure too.
        marker = os.path.join(self.tmp, "ran")
        self.write(self.src(a), "run_once_x.sh", "#!/bin/sh\ntouch '%s'\n" % marker)
        self.sh(a, ACTIONS, "save")
        self.write(b, ".config/chezmoi/chezmoi.toml", '[diff]\nexclude = ["scripts"]\n')
        p = run(self.env(b))
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertFalse(os.path.exists(marker))

    def test_a_script_run_by_a_template_already_here_is_code_too(self):
        a, b = self.a, self.b
        self.write(self.src(a), "dot_t.tmpl", '{{ output "sh" (joinPath .chezmoi.sourceDir "bin/x") }}')
        self.write(self.src(a), "bin/x", "echo one\n")
        self.two_with({".cfg/app.conf": "x=1\n"})
        self.write(self.src(a), "bin/x", "echo two\n")
        self.sh(a, ACTIONS, "save")
        p = self.sh(b, ACTIONS, "apply", answers="n\n")
        self.assertIn("echo two", p.stdout)
        self.assertEqual(self.read(b)["behind"], 1)

    def test_code_only_on_this_computer_cannot_run_a_new_helper_unseen(self):
        """The template or hook is here, not in what comes from the repo; the helper it runs is."""
        def commit(b):
            self.sh(b, "git", "-C", self.src(b), "add", ".")
            self.sh(b, "git", "-C", self.src(b), "commit", "-qm", "mine")
        call = '{{ output "sh" (joinPath .chezmoi.sourceDir "bin/x") }}'
        cases = {
            "committed": lambda b: (self.write(self.src(b), "dot_t.tmpl", call), commit(b)),
            "edited": lambda b: (self.write(self.src(b), "dot_t.tmpl", "x"), commit(b), self.write(self.src(b), "dot_t.tmpl", call)),
            "untracked": lambda b: self.write(self.src(b), "dot_t.tmpl", call),
            "hook": lambda b: self.write(b, ".config/chezmoi/chezmoi.toml",
                                         '[hooks.read-source-state.pre]\ncommand = "sh"\nargs = ["%s/bin/x"]\n' % self.src(b)),
        }
        for i, (name, make) in enumerate(cases.items()):
            with self.subTest(name):
                if i:
                    self.tearDown()
                    self.setUp()
                a, b = self.a, self.b
                marker = os.path.join(self.tmp, "ran")
                self.write(self.src(a), "bin/x", "true\n")
                self.write(self.src(a), ".chezmoiignore", "bin\n")
                self.two_with({".cfg/app.conf": "x=1\n"})
                make(b)
                self.write(self.src(a), "bin/x", "touch '%s'\n" % marker)
                self.sh(a, ACTIONS, "save")
                p = self.sh(b, ACTIONS, "apply", answers="n\n")
                self.assertIn("touch", p.stdout)
                self.read(b, fetch=True)
                self.assertFalse(os.path.exists(marker))
                self.assertEqual(self.read(b)["behind"], 1)
                self.sh(b, ACTIONS, "apply", answers="y\n")
                self.assertTrue(os.path.exists(marker), "the case is real: after a yes it runs")

    def test_agent_files_need_their_own_yes(self):
        a, b = self.a, self.b
        self.two_with({".cfg/app.conf": "x=1\n"})
        self.write(a, ".cfg/app.conf", "x=2\n")
        self.write(a, ".claude/skills/one/SKILL.md", "do it\n")
        self.write(a, "work/AGENTS.md", "rules\n")
        os.symlink("/etc/hostname", os.path.join(a, ".claude/link"))
        self.sh(a, self.cz, "add", os.path.join(a, ".claude"), os.path.join(a, "work"))
        self.sh(a, ACTIONS, "save")
        p = self.sh(b, ACTIONS, "apply", answers="y\ny\nn\n")
        self.assertIn("do it", p.stdout.partition("AI agents")[2])
        self.assertEqual(self.text(b, ".cfg/app.conf"), "x=2\n")
        self.assertFalse(os.path.lexists(os.path.join(b, ".claude")))
        self.assertFalse(os.path.exists(os.path.join(b, "work/AGENTS.md")))
        self.sh(b, ACTIONS, "apply", answers="y\n")
        self.assertEqual(self.text(b, ".claude/skills/one/SKILL.md"), "do it\n")
        self.assertTrue(os.path.islink(os.path.join(b, ".claude/link")))
        self.assertEqual(self.text(b, "work/AGENTS.md"), "rules\n")
        self.assertIn("Nothing to apply", self.sh(b, ACTIONS, "apply").stdout)

    def test_setup_does_not_run_the_repos_code_before_a_yes(self):
        marker = os.path.join(self.tmp, "ran")
        self.theirs_with_code(".chezmoi.toml.tmpl", '{{ $x := output "touch" "%s" }}\n' % marker)
        c = self.home("c")
        p = self.sh(c, ACTIONS, "setup", ok=False, answers=self.remote + "\nn\n")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(self.read(c)["error"], "nosource")
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(os.listdir(os.path.join(c, ".local/share")), [])
        self.sh(c, ACTIONS, "setup", answers=self.remote + "\ny\n")
        self.assertTrue(os.path.exists(marker))
        self.assertTrue(self.read(c)["ok"])

    def test_both_machines_saved_different_files(self):
        a, b = self.a, self.b
        self.write(a, ".cfg/one", "1\n")
        self.write(a, ".cfg/two", "2\n")
        self.sh(a, self.cz, "init")
        src = os.path.join(a, ".local/share/chezmoi")
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg"))
        self.sh(a, "git", "-C", src, "remote", "add", "origin", self.remote)
        self.sh(a, ACTIONS, "save")
        self.sh(b, self.cz, "init", "--apply", self.remote)

        self.write(a, ".cfg/one", "1a\n")
        self.sh(a, ACTIONS, "save")
        self.write(b, ".cfg/two", "2b\n")
        # B's save puts its commit on top of A's instead of failing the push.
        self.sh(b, ACTIONS, "save", answers="y\n")
        s = self.read(b, fetch=True)
        self.assertEqual((s["ahead"], s["behind"]), (0, 0), s)
        self.assertEqual(s["pending"], [{"path": "~/.cfg/one", "kind": "modified"}])
        self.sh(b, ACTIONS, "apply", answers="y\n")
        with open(os.path.join(b, ".cfg/one")) as f:
            self.assertEqual(f.read(), "1a\n")

    def two_with(self, files):
        for rel, text in files.items():
            self.write(self.a, rel, text)
        self.sh(self.a, self.cz, "init")
        self.sh(self.a, self.cz, "add", *[os.path.join(self.a, r) for r in files])
        self.sh(self.a, "git", "-C", os.path.join(self.a, ".local/share/chezmoi"), "remote", "add", "origin", self.remote)
        self.sh(self.a, ACTIONS, "save")
        self.sh(self.b, self.cz, "init", "--apply", self.remote)

    def text(self, home, rel):
        with open(os.path.join(home, rel)) as f:
            return f.read()

    def test_a_file_changed_on_both_computers_is_marked_before_sending(self):
        a, b = self.a, self.b
        self.two_with({".cfg/one": "1\n", ".cfg/two words": "2\n"})
        self.write(a, ".cfg/two words", "2a\n")
        self.sh(a, ACTIONS, "save")
        self.write(b, ".cfg/one", "1b\n")
        self.write(b, ".cfg/two words", "2b\n")
        self.assertFalse(any("both" in r for r in self.read(b)["local"]), "not known before a fetch")
        rows = {r["path"]: r.get("both", False) for r in self.read(b, fetch=True)["local"]}
        self.assertEqual(rows, {"~/.cfg/one": False, "~/.cfg/two words": True})

    def take(self, home, path, answer):
        return subprocess.run([ACTIONS, "take", path], env=self.env(home), cwd=home, capture_output=True, text=True, input=answer)

    def test_take_replaces_one_file_only_and_only_on_a_yes(self):
        b = self.b
        self.two_with({".cfg/one": "1\n", ".cfg/two words": "2\n"})
        self.write(b, ".cfg/one", "1b\n")
        self.write(b, ".cfg/two words", "2b\n")
        for answer in ("", "\n", "n\n"):
            p = self.take(b, "~/.cfg/two words", answer)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("2b", p.stdout, "the difference is shown first")
            self.assertEqual(self.text(b, ".cfg/two words"), "2b\n")
        p = self.take(b, "~/.cfg/two words", "y\n")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.text(b, ".cfg/two words"), "2\n")
        self.assertEqual(self.text(b, ".cfg/one"), "1b\n", "the other edit stays")
        self.assertEqual([r["path"] for r in self.read(b)["local"]], ["~/.cfg/one"])
        # A deleted file comes back, its folder too; a folder row leaves the files in it alone.
        shutil.rmtree(os.path.join(b, ".cfg"))
        self.take(b, "~/.cfg/one", "y\n")
        self.assertEqual(self.text(b, ".cfg/one"), "1\n")
        self.write(b, ".cfg/one", "1b\n")
        self.take(b, "~/.cfg", "y\n")
        self.assertEqual(self.text(b, ".cfg/one"), "1b\n")
        self.assertNotEqual(self.take(b, "", "y\n").returncode, 0, "no path is never the whole home folder")

    def setup_watched(self):
        a = self.a
        self.write(a, ".skills/one/SKILL.md", "one\n")
        self.sh(a, self.cz, "init")
        src = os.path.join(a, ".local/share/chezmoi")
        self.write(src, ".chezmoidata/dotfiles.toml", '[dotfiles]\nwatch = ["~/.skills"]\n')
        self.sh(a, self.cz, "add", os.path.join(a, ".skills/one"))
        self.sh(a, "git", "-C", src, "remote", "add", "origin", self.remote)
        self.sh(a, ACTIONS, "save")
        return src

    def managed(self, home):
        return self.sh(home, self.cz, "managed", "--path-style=relative").stdout.split("\n")

    def test_a_newline_in_a_file_name_cannot_pull_in_a_private_file(self):
        a = self.a
        self.setup_watched()
        self.write(a, ".secret", "private\n")
        # "x<newline>.secret": split at the newline it names ~/.skills/x (which
        # exists) and ".secret", relative to the home folder Send runs in.
        self.write(a, ".skills/x", "decoy\n")
        self.write(a, ".skills/x\n.secret", "planted\n")
        self.sh(a, ACTIONS, "save", ok=False)
        self.assertNotIn(".secret", self.managed(a))

    def test_a_folder_others_can_write_to_is_never_added_from(self):
        """Someone who can write to a folder on the way could swap it for a link
        to a private folder between the check and chezmoi's read."""
        a = self.a
        self.setup_watched()
        self.write(a, ".skills/shared/notes/SKILL.md", "hello\n")
        os.chmod(os.path.join(a, ".skills/shared"), 0o777)
        self.write(a, ".skills/mine/SKILL.md", "mine\n")
        p = self.sh(a, ACTIONS, "save", ok=False)
        managed = self.managed(a)
        self.assertNotIn(".skills/shared/notes/SKILL.md", managed, p.stdout + p.stderr)
        self.assertNotIn(".skills/shared", managed)
        self.assertIn(".skills/mine/SKILL.md", managed)

    def test_an_edited_file_in_a_folder_others_can_write_to_is_not_re_added(self):
        a = self.a
        src = self.setup_watched()
        self.write(a, ".cfg/shared/app.conf", "x=1\n")
        self.write(a, ".cfg/mine.conf", "y=1\n")
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg/shared/app.conf"), os.path.join(a, ".cfg/mine.conf"))
        self.sh(a, ACTIONS, "save")
        self.write(a, ".cfg/shared/app.conf", "x=2\n")
        self.write(a, ".cfg/mine.conf", "y=2\n")
        os.chmod(os.path.join(a, ".cfg/shared"), 0o777)
        p = self.sh(a, ACTIONS, "save")
        self.assertIn("app.conf", p.stderr)
        with open(os.path.join(src, "dot_cfg/shared/app.conf")) as f:
            self.assertEqual(f.read(), "x=1\n", "the repo keeps the old content")
        with open(os.path.join(src, "dot_cfg/mine.conf")) as f:
            self.assertEqual(f.read(), "y=2\n")

    def test_without_gitleaks_an_edit_is_sent_only_on_a_yes(self):
        a = self.a
        src = self.setup_watched()
        self.write(a, ".cfg/app.conf", "x=1\n")
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg/app.conf"))
        self.sh(a, ACTIONS, "save")
        self.write(a, ".cfg/app.conf", "x=2\n")
        env = self.env(a)
        del env["DOTFILES_UNSCANNED_OK"]
        no = subprocess.run([ACTIONS, "save"], env=env, cwd=a, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertNotEqual(no.returncode, 0)
        with open(os.path.join(src, "dot_cfg/app.conf")) as f:
            self.assertEqual(f.read(), "x=1\n")
        yes = subprocess.run([ACTIONS, "save"], env=env, cwd=a, capture_output=True, text=True, input="y\n")
        self.assertEqual(yes.returncode, 0, yes.stdout + yes.stderr)
        with open(os.path.join(src, "dot_cfg/app.conf")) as f:
            self.assertEqual(f.read(), "x=2\n")

    def test_a_deleted_folder_is_one_row(self):
        local, _, _ = state.parse_status("DA .s/x\nDA .s/x/f\nDA .s/xy\nMM .s/z\n")
        self.assertEqual([r["path"] for r in local], ["~/.s/x", "~/.s/xy", "~/.s/z"])

    def deleted_here(self):
        a = self.a
        src = self.setup_watched()
        self.write(a, ".cfg/old.conf", "x=1\n")
        self.write(a, ".cfg/keep.conf", "y=1\n")
        self.write(a, ".skills/gone/deep/SKILL.md", "bye\n")
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg"))
        self.sh(a, ACTIONS, "save")
        os.remove(os.path.join(a, ".cfg/old.conf"))
        shutil.rmtree(os.path.join(a, ".skills/gone"))
        return a, src

    def test_a_watched_folder_new_to_the_repo_is_sent_before_the_old_one_leaves(self):
        a, src = self.a, self.setup_watched()
        self.write(src, ".chezmoidata/dotfiles.toml", '[dotfiles]\nwatch = ["~/.skills", "~/.lib/skills"]\n')
        os.makedirs(os.path.join(a, ".lib"))
        os.rename(os.path.join(a, ".skills/one"), os.path.join(a, ".lib/one"))
        os.makedirs(os.path.join(a, ".lib/skills"))
        os.rename(os.path.join(a, ".lib/one"), os.path.join(a, ".lib/skills/one"))
        p = self.sh(a, ACTIONS, "save", answers="y\n")
        self.assertIn(".lib/skills/one/SKILL.md", self.managed(a), p.stdout + p.stderr)
        self.assertNotIn(".skills/one/SKILL.md", self.managed(a))
        self.assertLess(p.stdout.index("  + "), p.stdout.index("Deleted on this computer"))
        self.assertEqual(self.read(a)["local"], [])

    def test_a_new_file_left_out_is_named_at_the_end(self):
        a = self.a
        self.setup_watched()
        self.write(a, ".skills/shared/SKILL.md", "x\n")
        os.chmod(os.path.join(a, ".skills/shared"), 0o777)
        p = self.sh(a, ACTIONS, "save")
        self.assertIn(".skills/shared", p.stdout.partition("Still not in the repo")[2])

    def test_files_deleted_here_leave_the_repo_on_a_yes(self):
        a, _ = self.deleted_here()
        self.assertEqual({r["path"]: r["kind"] for r in self.read(a)["local"]},
                         {"~/.cfg/old.conf": "deleted", "~/.skills/gone": "deleted"})
        p = self.sh(a, ACTIONS, "save", answers="y\n")
        self.assertNotIn("Still not", p.stdout)
        s = self.read(a)
        self.assertEqual((s["local"], s["uncommitted"], s["ahead"]), ([], 0, 0), s)
        managed = self.managed(a)
        self.assertNotIn(".cfg/old.conf", managed)
        self.assertNotIn(".skills/gone", managed)
        self.assertIn(".cfg/keep.conf", managed)

    def test_files_deleted_here_stay_in_the_repo_without_a_yes(self):
        a, _ = self.deleted_here()
        self.write(a, ".cfg/keep.conf", "y=2\n")
        p = self.sh(a, ACTIONS, "save")
        self.assertIn("Still not in the repo", p.stdout)
        self.assertIn(".cfg/old.conf", self.managed(a))
        # The rest was sent all the same.
        self.assertEqual({r["kind"] for r in self.read(a)["local"]}, {"deleted"})
        self.assertEqual(self.read(a)["ahead"], 0)

    def test_a_folder_with_changed_permissions_is_sent(self):
        a, src = self.a, self.setup_watched()
        for name in ("plain", "exact"):
            self.write(a, ".cfg/%s/f" % name, "1\n")
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg/plain"))
        self.sh(a, self.cz, "add", "--exact", os.path.join(a, ".cfg/exact"))
        self.sh(a, ACTIONS, "save")
        for name in ("plain", "exact"):
            self.write(a, ".cfg/%s/not-asked-for" % name, "2\n")
            os.chmod(os.path.join(a, ".cfg", name), 0o700)
        p = self.sh(a, ACTIONS, "save")
        self.assertEqual([r for r in self.read(a)["local"] if r["path"].endswith(("plain", "exact"))], [], p.stdout)
        self.assertNotIn(".cfg/plain/not-asked-for", self.managed(a))
        self.assertIn("exact_private_exact", os.listdir(os.path.join(src, "dot_cfg")))
        self.assertIn("private_plain", os.listdir(os.path.join(src, "dot_cfg")))

    def test_the_home_folder_itself_is_never_a_watched_folder(self):
        a = self.a
        src = self.setup_watched()
        self.write(src, ".chezmoidata/dotfiles.toml", '[dotfiles]\nwatch = ["~", "/", "~/.skills"]\n')
        self.write(a, ".private-note", "mine\n")
        self.sh(a, ACTIONS, "save")
        self.assertNotIn(".private-note", self.managed(a))

    def test_a_blocked_file_is_told_apart_before_sending(self):
        a = self.a
        self.setup_watched()
        self.write(a, ".skills/shared/SKILL.md", "x\n")
        os.chmod(os.path.join(a, ".skills/shared"), 0o777)
        rows = {r["path"]: r["kind"] for r in self.read(a)["local"]}
        self.assertEqual(rows.get("~/.skills/shared"), "blocked")
        self.sh(a, ACTIONS, "save")
        self.assertNotIn(".skills/shared", self.managed(a))

    def test_a_new_file_with_a_secret_is_refused_and_nothing_is_pushed(self):
        a = self.a
        self.setup_watched()
        before = self.sh(a, "git", "-C", self.remote, "rev-parse", "HEAD").stdout
        token = "gh" + "p_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"
        self.write(a, ".skills/two/SKILL.md", "token = " + token + "\n")
        p = self.sh(a, ACTIONS, "save", ok=False)
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.sh(a, "git", "-C", self.remote, "rev-parse", "HEAD").stdout, before)
        self.assertNotIn(".skills/two/SKILL.md", self.managed(a))

    def test_first_run_setup_connects_a_repo_without_applying_it(self):
        a, b = self.a, self.b
        self.write(a, ".cfg/one", "1\n")
        self.sh(a, self.cz, "init")
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg/one"))
        self.sh(a, "git", "-C", os.path.join(a, ".local/share/chezmoi"), "remote", "add", "origin", self.remote)
        self.sh(a, ACTIONS, "save")
        # Machine B has chezmoi and nothing else: the widget's "Connect a repo".
        self.assertEqual(self.read(b)["error"], "nosource")
        p = subprocess.run([ACTIONS, "setup"], env=self.env(b), cwd=b, capture_output=True, text=True, input=self.remote + "\ny\n")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.exists(os.path.join(b, ".cfg/one")), "nothing is applied by setup")
        s = self.read(b)
        self.assertTrue(s["ok"])
        self.assertIn({"path": "~/.cfg/one", "kind": "added"}, s["pending"])
        # Empty answer: a new, empty repo.
        c = self.home("c")
        p = subprocess.run([ACTIONS, "setup"], env=self.env(c), cwd=c, capture_output=True, text=True, input="\n")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(self.read(c)["ok"])

    def test_offline_fetch_is_reported_not_fatal(self):
        a = self.a
        self.write(a, ".cfg/one", "1\n")
        self.sh(a, self.cz, "init")
        src = os.path.join(a, ".local/share/chezmoi")
        self.sh(a, self.cz, "add", os.path.join(a, ".cfg/one"))
        self.sh(a, "git", "-C", src, "remote", "add", "origin", "https://127.0.0.1:9/nobody/none.git")
        s = self.read(a, fetch=True)
        self.assertTrue(s["ok"])
        self.assertEqual(s["fetch"]["error"], "offline")
        self.assertEqual(s["remote"], "nobody/none")


if __name__ == "__main__":
    unittest.main()
