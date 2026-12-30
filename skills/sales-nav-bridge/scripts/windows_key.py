"""Opt-in read of exactly one manually created Windows Generic Credential."""
import ctypes
import os
from bridge import Blocked
from private_key import key_value

TARGET="ProspSalesNavBridge"
USERNAME="ProspV1"
CRED_TYPE_GENERIC=1
ERROR_NOT_FOUND=1168
MAX_BLOB_BYTES=2560  # CRED_MAX_CREDENTIAL_BLOB_SIZE

class FILETIME(ctypes.Structure):
    _fields_=[("dwLowDateTime",ctypes.c_uint32),("dwHighDateTime",ctypes.c_uint32)]

class CREDENTIALW(ctypes.Structure):
    _fields_=[
        ("Flags",ctypes.c_uint32),("Type",ctypes.c_uint32),
        ("TargetName",ctypes.c_wchar_p),("Comment",ctypes.c_wchar_p),
        ("LastWritten",FILETIME),("CredentialBlobSize",ctypes.c_uint32),
        ("CredentialBlob",ctypes.POINTER(ctypes.c_ubyte)),("Persist",ctypes.c_uint32),
        ("AttributeCount",ctypes.c_uint32),("Attributes",ctypes.c_void_p),
        ("TargetAlias",ctypes.c_wchar_p),("UserName",ctypes.c_wchar_p)
    ]

def decode_blob(blob):
    # Windows GUI text credentials are expected to be UTF-16LE; generic
    # blobs are application-defined, so reject unsupported encodings.
    if not isinstance(blob,bytes) or not 2<=len(blob)<=MAX_BLOB_BYTES or len(blob)%2:
        raise Blocked("Windows credential is not a supported text key")
    try: text=blob.decode("utf-16-le")
    except UnicodeDecodeError:
        raise Blocked("Windows credential is not a supported text key") from None
    if text.endswith("\x00"): text=text[:-1]
    return key_value(text)

def _read_exact(read,free,last_error):
    """Native ABI seam; only the fixed service/type is ever requested."""
    ptr=ctypes.POINTER(CREDENTIALW)()
    if not read(TARGET,CRED_TYPE_GENERIC,0,ctypes.byref(ptr)):
        if last_error()==ERROR_NOT_FOUND: return None
        raise Blocked("Windows credential unavailable in this logon session")
    if not ptr: raise Blocked("Windows credential returned no record")
    try:
        record=ptr.contents
        if record.Type!=CRED_TYPE_GENERIC or record.TargetName!=TARGET or record.UserName!=USERNAME:
            raise Blocked("Windows credential target, type or username does not match")
        length=record.CredentialBlobSize
        if not 2<=length<=MAX_BLOB_BYTES or length%2 or not record.CredentialBlob:
            raise Blocked("Windows credential size or encoding invalid")
        return decode_blob(ctypes.string_at(record.CredentialBlob,length))
    finally:
        free(ctypes.cast(ptr,ctypes.c_void_p))

def read_windows_key():
    if os.name!="nt": raise Blocked("Windows Credential Manager is available only on Windows")
    try:
        api=ctypes.WinDLL("Advapi32.dll",use_last_error=True)
        read=api.CredReadW
        read.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
        read.restype=ctypes.c_int
        free=api.CredFree
        free.argtypes=[ctypes.c_void_p]
        free.restype=None
    except (AttributeError,OSError):
        raise Blocked("Windows Credential Manager read API unavailable") from None
    return _read_exact(read,free,ctypes.get_last_error)
