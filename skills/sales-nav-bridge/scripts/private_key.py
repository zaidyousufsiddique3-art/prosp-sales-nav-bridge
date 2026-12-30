"""One fixed, private local V1 credential file. No shell parsing or secret output."""
import os
import re
import stat
import subprocess
from pathlib import Path
from bridge import Blocked, private_output_path

NAME="PROSP_V1_API_KEY"
FOLDER=".prosp-sales-nav-bridge"
FILENAME=".env.local"
MAX_BYTES=4096
# Accept ordinary opaque ASCII credentials. No quotes, whitespace, shell
# interpolation, comments, assignments or control characters in the value.
VALUE=re.compile(r"[A-Za-z0-9._~+/=:-]{1,4000}\Z")

def key_value(value):
    if not isinstance(value,str) or not VALUE.fullmatch(value):
        raise Blocked("V1 key format invalid; use the exact key, with no quotes or spaces")
    return value

def parse_key(raw):
    if len(raw)>MAX_BYTES: raise Blocked("Private key file too large")
    try: text=raw.decode("utf-8-sig")
    except UnicodeDecodeError: raise Blocked("Private key file must be UTF-8") from None
    # One exact assignment, optional final newline. Windows CRLF is supported.
    if text.endswith("\r\n"): text=text[:-2]
    elif text.endswith("\n"): text=text[:-1]
    prefix=NAME+"="
    if not text.startswith(prefix) or "\n" in text or "\r" in text:
        raise Blocked("Private key file must contain exactly one expected assignment")
    value=text[len(prefix):]
    return key_value(value) if value else None

def paths(home=None):
    # home override is test-only; CLI always uses this user's profile.
    base=Path.home() if home is None else Path(home)
    if not base.is_absolute() or base.is_symlink() or base.resolve()!=base:
        raise Blocked("User profile path is not a verified direct local directory")
    directory=base/FOLDER
    private_output_path(directory/FILENAME)
    return directory,directory/FILENAME

def is_reparse(path):
    s=path.lstat()
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0))

def windows_acl(path,create=False,is_dir=False):
    """No secret data passed to PowerShell. Configure only a newly created path."""
    identity_script=r'''
$ErrorActionPreference='Stop'
$p=$env:BRIDGE_ACL_PATH
$sid=[System.Security.Principal.WindowsIdentity]::GetCurrent().User
$acl=Get-Acl -LiteralPath $p
if ($env:BRIDGE_ACL_CREATE -eq '1') {
  $acl.SetAccessRuleProtection($true,$false)
  foreach ($r in @($acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]))) {
    [void]$acl.RemoveAccessRuleSpecific($r)
  }
  $inherit=if ($env:BRIDGE_ACL_DIRECTORY -eq '1') {'ContainerInherit,ObjectInherit'} else {'None'}
  $rule=[System.Security.AccessControl.FileSystemAccessRule]::new($sid,[System.Security.AccessControl.FileSystemRights]::FullControl,[System.Security.AccessControl.InheritanceFlags]$inherit,[System.Security.AccessControl.PropagationFlags]::None,[System.Security.AccessControl.AccessControlType]::Allow)
  $acl.AddAccessRule($rule)
  Set-Acl -LiteralPath $p -AclObject $acl
}
$acl=Get-Acl -LiteralPath $p
$rules=@($acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]))
if ($acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { exit 2 }
if ($env:BRIDGE_ACL_DIRECTORY -eq '1' -and -not $acl.AreAccessRulesProtected) { exit 2 }
if ($rules.Count -lt 1) { exit 2 }
foreach ($r in $rules) {
  if ($r.IdentityReference.Value -ne $sid.Value -or $r.AccessControlType -ne 'Allow') { exit 2 }
}
if (-not ($rules | Where-Object {($_.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::FullControl) -eq [System.Security.AccessControl.FileSystemRights]::FullControl})) { exit 2 }
exit 0
'''
    env=dict(os.environ,BRIDGE_ACL_PATH=str(path),BRIDGE_ACL_CREATE="1" if create else "0",BRIDGE_ACL_DIRECTORY="1" if is_dir else "0")
    # Do not pass any configured credential to the child environment.
    env.pop(NAME,None)
    try:
        r=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",identity_script],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15,check=False)
    except (OSError,subprocess.TimeoutExpired): raise Blocked("Windows private ACL could not be verified; use masked terminal input") from None
    if r.returncode!=0: raise Blocked("Windows private ACL could not be verified; use masked terminal input")

def check_path(path,is_dir=False,created=False):
    if is_reparse(path): raise Blocked("Private key path must not be a symbolic link or reparse point")
    info=path.lstat()
    if is_dir and not stat.S_ISDIR(info.st_mode) or not is_dir and not stat.S_ISREG(info.st_mode):
        raise Blocked("Private key path has the wrong file type")
    if not is_dir and info.st_nlink!=1:
        raise Blocked("Private key file has multiple hard links")
    if os.name=="nt":
        windows_acl(path,create=created,is_dir=is_dir)
    else:
        if info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=(0o700 if is_dir else 0o600):
            raise Blocked("Private key permissions unsafe; require owner-only folder 0700 and file 0600")
    return info

def initialize(home=None):
    directory,file=paths(home)
    try:
        directory.mkdir(mode=0o700)
        created_dir=True
    except FileExistsError: created_dir=False
    check_path(directory,is_dir=True,created=created_dir)
    try:
        fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,"O_NOFOLLOW",0),0o600)
    except FileExistsError:
        check_path(file)
        return file,"already exists (not read or overwritten)"
    with os.fdopen(fd,"wb") as f:
        f.write((NAME+"=\n").encode());f.flush();os.fsync(f.fileno())
    check_path(file,created=True)
    return file,"created blank template"

def load_key_file(home=None):
    directory,file=paths(home)
    try: check_path(directory,is_dir=True)
    except FileNotFoundError: return None
    try: before=check_path(file)
    except FileNotFoundError: return None
    flags=os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0)
    fd=os.open(file,flags)
    with os.fdopen(fd,"rb") as f:
        info=os.fstat(f.fileno())
        if (info.st_dev,info.st_ino)!=(before.st_dev,before.st_ino) or not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
            raise Blocked("Private key file changed during opening")
        if os.name!="nt" and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1):
            raise Blocked("Private key file permissions changed")
        return parse_key(f.read(MAX_BYTES+1))

def resolve_key(environ=None,home=None):
    env=os.environ if environ is None else environ
    if NAME in env and env[NAME]:
        return key_value(env[NAME])
    return load_key_file(home)
