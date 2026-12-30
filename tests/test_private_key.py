import contextlib
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"skills/sales-nav-bridge/scripts"))
from bridge import Blocked
from private_key import initialize,load_key_file,resolve_key,parse_key,windows_acl,NAME,FOLDER,FILENAME
import v1

class TestPrivateKey(unittest.TestCase):
    def setUp(self):
        # Same synthetic runner marker accommodation as the bridge tests.
        temp=Path(tempfile.gettempdir()).resolve()
        markers={p/".git" for p in (temp,*temp.parents)}
        original=Path.exists
        fixture=patch.object(Path,"exists",lambda path:False if path in markers else original(path))
        fixture.start(); self.addCleanup(fixture.stop)
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name).resolve()
    def test_template_no_overwrite(self):
        path,status=initialize(self.home)
        self.assertEqual(status,"created blank template")
        self.assertEqual(path,self.home/FOLDER/FILENAME)
        self.assertEqual(path.read_bytes(),(NAME+"=\n").encode())
        path.write_text(NAME+"=synthetic-key-example\n",encoding="utf-8")
        before=path.read_bytes()
        same,status=initialize(self.home)
        self.assertEqual(same,path)
        self.assertIn("not read or overwritten",status)
        self.assertEqual(path.read_bytes(),before)
    def test_file_load_and_env_precedence(self):
        path,_=initialize(self.home)
        self.assertIsNone(load_key_file(self.home))
        path.write_text(NAME+"=sample-key-123\n",encoding="utf-8")
        self.assertEqual(load_key_file(self.home),"sample-key-123")
        self.assertEqual(resolve_key({},self.home),"sample-key-123")
        self.assertEqual(resolve_key({NAME:"different-synthetic"},self.home),"different-synthetic")
        with self.assertRaises(Blocked): resolve_key({NAME:"bad key"},self.home)
    def test_malformed(self):
        for raw in [b"OTHER=example",b"PROSP_V1_API_KEY=one\nPROSP_V1_API_KEY=two",b"PROSP_V1_API_KEY=example\nOTHER=sample",b"PROSP_V1_API_KEY=\x00",b'PROSP_V1_API_KEY="quoted"',b"PROSP_V1_API_KEY=${HOME}",b"PROSP_V1_API_KEY=one two",b"PROSP_V1_API_KEY=example\n\n"]:
            with self.subTest(raw=raw),self.assertRaises(Blocked):parse_key(raw)
        self.assertEqual(parse_key(b"PROSP_V1_API_KEY=sample-token\r\n"),"sample-token")
    @unittest.skipIf(os.name=="nt","POSIX specific mode guard")
    def test_posix_permissions(self):
        path,_=initialize(self.home)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode),0o700)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
        path.chmod(0o644)
        with self.assertRaises(Blocked):load_key_file(self.home)
        with self.assertRaises(Blocked):initialize(self.home)
    @unittest.skipIf(os.name=="nt","Symlink creation requires Windows privilege")
    def test_symlink(self):
        directory=self.home/FOLDER
        directory.mkdir(mode=0o700)
        target=self.home/"outside"; target.write_text(NAME+"=synthetic")
        (directory/FILENAME).symlink_to(target)
        with self.assertRaises(Blocked):load_key_file(self.home)
        with self.assertRaises(Blocked):initialize(self.home)
        self.assertEqual(target.read_text(),NAME+"=synthetic")
    @unittest.skipIf(os.name=="nt","Hard link creation can require permissions")
    def test_hardlink(self):
        path,_=initialize(self.home)
        os.link(path,self.home/"other")
        with self.assertRaises(Blocked): load_key_file(self.home)
        with self.assertRaises(Blocked): initialize(self.home)
    def test_windows_acl_failure_does_not_leak(self):
        from types import SimpleNamespace
        secret="synthetic-do-not-echo"
        with patch.dict(os.environ,{NAME:secret}),patch("private_key.subprocess.run",return_value=SimpleNamespace(returncode=2)) as run:
            with self.assertRaises(Blocked) as exc:
                windows_acl(self.home/FOLDER)
            self.assertNotIn(secret,str(exc.exception))
            self.assertNotIn(NAME,run.call_args.kwargs["env"])
    def test_repo_guard(self):
        (self.home/".git").mkdir()
        with self.assertRaises(Blocked):initialize(self.home)
    def test_setup_no_auth_or_secret_output(self):
        saved="synthetic-do-not-echo"
        path,_=initialize(self.home)
        path.write_text(NAME+"="+saved,encoding="utf-8")
        result=io.StringIO()
        with patch.object(v1,"initialize",lambda:initialize(self.home)),patch.object(v1,"resolve_key",side_effect=AssertionError("setup must not read key")),patch.object(v1,"request",side_effect=AssertionError("setup must not call API")),patch.object(sys,"argv",["v1.py","setup"]),contextlib.redirect_stdout(result):
            v1.main()
        self.assertNotIn(saved,result.getvalue())
        self.assertIn("already exists",result.getvalue())
    def test_status_no_api_no_echo(self):
        for key,expected in [(None,"not configured"),("synthetic-do-not-echo","configured locally")]:
            with self.subTest(expected=expected):
                output=io.StringIO()
                with patch.object(v1,"resolve_key",return_value=key),patch.object(v1,"request",side_effect=AssertionError("status must not call API")),patch.object(sys,"argv",["v1.py","status"]),contextlib.redirect_stdout(output):
                    v1.main()
                self.assertIn(expected,output.getvalue())
                self.assertNotIn("synthetic-do-not-echo",output.getvalue())
    def test_status_invalid_permissions_redacted(self):
        output=io.StringIO()
        with patch.object(v1,"resolve_key",side_effect=Blocked("Private key permissions unsafe")),patch.object(v1,"request",side_effect=AssertionError("status must not call API")),patch.object(sys,"argv",["v1.py","status"]),contextlib.redirect_stderr(output),self.assertRaises(SystemExit) as raised:
            v1.main()
        self.assertEqual(raised.exception.code,2)
        self.assertIn("permissions unsafe",output.getvalue())
    def test_error_does_not_echo(self):
        value="synthetic-secret value"
        try: parse_key((NAME+"="+value).encode())
        except Blocked as exc: self.assertNotIn(value,str(exc))
        else:self.fail("malformed key accepted")
if __name__=="__main__":unittest.main()
