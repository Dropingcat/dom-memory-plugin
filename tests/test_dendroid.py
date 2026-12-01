#!/usr/bin/env python3
"""tests/test_dendroid.py"""
import sys; from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from dendroid import evaluate, DendroidReport, Finding


class TestDendroid:
    def test_clean_code_score_1(self):
        r = evaluate("def ok():\n    return 42\n", "clean.py")
        assert r.score == 1.0
        assert r.blocker_count == 0

    def test_bare_except_blocker(self):
        r = evaluate("try:\n    pass\nexcept:\n    pass\n", "bad.py")
        assert r.blocker_count >= 1
        assert any(f.heuristic_id == "D4" for f in r.findings)

    def test_syntax_error_score_0(self):
        r = evaluate("def broken(:", "syntax.py")
        assert r.score == 0.0
        assert r.blocker_count == 1

    def test_deep_nesting_flagged(self):
        src = "def f():\n    if a:\n        if b:\n            if c:\n                if d:\n                    if e:\n                        pass\n"
        r = evaluate(src, "deep.py")
        assert any(f.heuristic_id == "D2" for f in r.findings)

    def test_cyclomatic_flagged(self):
        src = "def f():\n    if a: pass\n    if b: pass\n    if c: pass\n    if d: pass\n    if e: pass\n    if g: pass\n    if h: pass\n    if i: pass\n    if j: pass\n    if k: pass\n    if l: pass\n"
        r = evaluate(src, "branchy.py")
        assert any(f.heuristic_id == "D1" for f in r.findings)

    def test_many_imports_flagged(self):
        src = "\n".join(f"import mod{i}" for i in range(20))
        r = evaluate(src, "many_imports.py")
        assert any(f.heuristic_id == "D3" for f in r.findings)

    def test_long_function_flagged(self):
        src = "def f():\n" + "\n".join("    pass" for _ in range(55))
        r = evaluate(src, "long.py")
        assert any(f.heuristic_id == "D5" for f in r.findings)

    def test_report_to_dict(self):
        r = evaluate("def ok(): pass", "ok.py")
        d = r.to_dict()
        assert "score" in d and "findings" in d

    def test_cli_clean_exit_0(self):
        from dendroid import main
        import tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("def ok(): pass\n")
            tmp = f.name
        try:
            rc = main([tmp])
            assert rc == 0
        finally:
            os.unlink(tmp)

    def test_cli_bare_except_exit_1(self):
        from dendroid import main
        import tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("try: pass\nexcept: pass\n")
            tmp = f.name
        try:
            rc = main([tmp])
            assert rc == 1
        finally:
            os.unlink(tmp)