import ctypes,contextlib,io,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"skills/sales-nav-bridge/scripts"))
from bridge import Blocked
from windows_key import TARGET,USERNAME,CREDENTIALW,_read_exact,decode_blob,read_windows_key,MAX_BLOB_BYTES
import v1
class NativeMock:
    def __init__(self,target=TARGET,username=USERNAME,kind=1,blob=None,reported_size=None):
        self.payload=blob if blob is not None else "synthetic-key-only".encode("utf-16-le")
        self.buffer=(ctypes.c_ubyte*len(self.payload)).from_buffer_copy(self.payload)
        self.record=CREDENTIALW()
        self.record.TargetName=target; self.record.UserName=username;self.record.Type=kind
        self.record.CredentialBlobSize=len(self.payload) if reported_size is None else reported_size
        self.record.CredentialBlob=ctypes.cast(self.buffer,ctypes.POINTER(ctypes.c_ubyte))
        self.pointer=ctypes.pointer(self.record)
        self.calls=[];self.frees=0
    def read(self,target,kind,flags,out):
        self.calls.append((target,kind,flags))
        ctypes.cast(out,ctypes.POINTER(ctypes.POINTER(CREDENTIALW)))[0]=self.pointer
        return 1
    def free(self,ptr): self.frees+=1
class TestWindowsKey(unittest.TestCase):
    def test_fixed_name_and_free(self):
        a=NativeMock()
        self.assertEqual(_read_exact(a.read,a.free,lambda:0),"synthetic-key-only")
        self.assertEqual(a.calls,[(TARGET,1,0)]);self.assertEqual(a.frees,1)
    def test_wrong_identity_and_size(self):
        for kwargs in [{"target":"other"},{"username":"other"},{"kind":2},{"reported_size":MAX_BLOB_BYTES+2},{"reported_size":1}]:
            a=NativeMock(**kwargs)
            with self.subTest(kwargs=kwargs),self.assertRaises(Blocked):_read_exact(a.read,a.free,lambda:0)
            self.assertEqual(a.frees,1)
    def test_encoding_validation(self):
        self.assertEqual(decode_blob("synthetic-token\x00".encode("utf-16-le")),"synthetic-token")
        for blob in [b"",b"x",b"x"*2562,"synthetic token".encode("utf-16-le"),"synthetic\x00token".encode("utf-16-le")]:
            with self.subTest(blob=blob),self.assertRaises(Blocked):decode_blob(blob)
    def test_missing_or_denied(self):
        def read(target,kind,flags,out):
            self.assertEqual((target,kind,flags),(TARGET,1,0));return 0
        def never_free(ptr):self.fail("no allocation")
        self.assertIsNone(_read_exact(read,never_free,lambda:1168))
        with self.assertRaises(Blocked):_read_exact(read,never_free,lambda:5)
    def test_opt_in_status_redacted(self):
        out=io.StringIO();secret="synthetic-no-echo"
        with patch.object(v1,"read_windows_key",return_value=secret) as read,patch.object(v1,"resolve_key",side_effect=AssertionError("must not inspect file")),patch.object(v1,"request",side_effect=AssertionError("no API")),patch.object(sys,"argv",["v1.py","--windows-key","status"]),contextlib.redirect_stdout(out):
            v1.main()
        read.assert_called_once();self.assertIn("configured locally",out.getvalue());self.assertNotIn(secret,out.getvalue())
    def test_default_status_never_reads_vault(self):
        out=io.StringIO()
        with patch.object(v1,"read_windows_key",side_effect=AssertionError("no opt-in")),patch.object(v1,"resolve_key",return_value=None),patch.object(sys,"argv",["v1.py","status"]),contextlib.redirect_stdout(out):v1.main()
        self.assertIn("not configured",out.getvalue())
    def test_setup_only_guidance(self):
        out=io.StringIO()
        with patch.object(v1,"read_windows_key",side_effect=AssertionError("no vault read")),patch.object(v1,"initialize",side_effect=AssertionError("no file creation")),patch.object(sys,"argv",["v1.py","--windows-key","setup"]),contextlib.redirect_stdout(out):v1.main()
        self.assertIn(TARGET,out.getvalue());self.assertIn(USERNAME,out.getvalue())
if __name__=="__main__":unittest.main()
