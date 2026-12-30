#!/usr/bin/env python3
"""Optional V1 destination discovery and separately authorized enrollment. No start/send."""
import argparse, csv, hashlib, json, os, sys
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError, URLError
from bridge import Blocked, canonical_profile, private_write, private_output_path
from private_key import initialize, resolve_key, key_value
from windows_key import read_windows_key,TARGET as WINDOWS_TARGET,USERNAME as WINDOWS_USERNAME

BASE="https://prosp.ai/api/v1"
ROUTES={
 "campaigns/lists": frozenset(), "contacts/lists":frozenset(), "senders/lists":frozenset(),
 "campaigns/status":frozenset({"campaign_id"}), "campaigns/leads":frozenset({"campaign_id"}),
 "leads":frozenset({"linkedin_url","list_id","campaign_id"})
}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**k): return None

def request(key, route, payload):
    if route not in ROUTES or set(payload)!=ROUTES[route]: raise Blocked("Unsupported endpoint or payload")
    if not key: raise Blocked("V1 authentication missing; use private local terminal environment")
    data=json.dumps(dict(payload,api_key=key)).encode()
    req=Request(BASE+"/"+route,data=data,method="POST",headers={"Content-Type":"application/json","Accept":"application/json"})
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=30) as r:
            raw=r.read(8*1024*1024+1)
            if len(raw)>8*1024*1024: return 0,{}
            value=json.loads(raw)
            return r.status,value if isinstance(value,dict) else {}
    except HTTPError as e: return e.code,{}
    except (URLError,TimeoutError,OSError,ValueError): return 0,{}

def read(call,route,body):
    status,response=call(route,body)
    if status!=200 or "data" not in response:
        raise Blocked("V1 read not confirmed, status "+str(status))
    return response["data"]

def discover(call):
    campaigns=read(call,"campaigns/lists",{})
    lists=read(call,"contacts/lists",{})
    senders=read(call,"senders/lists",{})
    if not all(isinstance(x,list) for x in (campaigns,lists,senders)):
        raise Blocked("Unexpected V1 discovery schema")
    return {"campaigns":campaigns,"lists":lists,"senders":senders}

def select(records,key,value):
    matches=[r for r in records if isinstance(r,dict) and str(r.get(key,""))==value]
    if len(matches)!=1: raise Blocked("Missing or ambiguous V1 identity")
    return matches[0]

def candidate_rows(path, expected_sender=None):
    raw=Path(path).read_bytes()
    if len(raw)>8*1024*1024: raise Blocked("CSV too large")
    import io
    table=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    urls=[]; seen=set()
    for row in table:
        if expected_sender is not None and row.get("source_sender_id")!=expected_sender:
            raise Blocked("CSV source sender does not match approved source")
        if row.get("source_review_status")!="resolved" or row.get("status")!="not_contacted_yet":
            raise Blocked("Unexpected or unreviewed CSV row")
        url=canonical_profile(row.get("canonical_profile_url"))
        if url in seen: raise Blocked("Duplicate in approved CSV")
        seen.add(url); urls.append(url)
    if not urls or len(urls)>10000: raise Blocked("Invalid approved CSV count")
    return urls,hashlib.sha256(raw).hexdigest()

def preflight(call, target, urls):
    for field in ("campaign_id","list_id","sender_url","source_sender_id","workspace_name"):
        if not isinstance(target.get(field),str) or not target[field].strip(): raise Blocked("Missing V1 destination or source identity")
    if target.get("sender_mapping_confirmed_in_v1_ui") is not True or target.get("workspace_confirmed_in_v1_ui") is not True or target.get("cross_version_duplicate_review_confirmed") is not True:
        raise Blocked("Confirm workspace, campaign-specific sender and cross-version duplicate review in authorized V1 UI")
    if target.get("source_sender_match_confirmed") is not True:
        raise Blocked("Confirm V1 sender matches exact V2 search sender")
    found=discover(call)
    campaign=select(found["campaigns"],"campaign_id",target["campaign_id"])
    select(found["lists"],"id",target["list_id"])
    match=[s for s in found["senders"] if isinstance(s,dict) and s.get("linkedin_url") and canonical_profile(s["linkedin_url"])==canonical_profile(target["sender_url"])]
    if len(match)!=1: raise Blocked("Missing or ambiguous V1 sender")
    existing=set(); selected_active=None
    for item in found["campaigns"]:
        cid=str(item.get("campaign_id",""))
        if not cid: raise Blocked("Missing campaign ID")
        status=read(call,"campaigns/status",{"campaign_id":cid})
        if not isinstance(status,dict) or type(status.get("is_active"))!=bool: raise Blocked("Campaign status unknown")
        if cid==target["campaign_id"]: selected_active=status["is_active"]
        # Target and all active campaigns are checked; API has no workspace-wide contact lookup.
        if cid==target["campaign_id"] or status["is_active"]:
            leads=read(call,"campaigns/leads",{"campaign_id":cid})
            if not isinstance(leads,list): raise Blocked("Campaign lead list unknown")
            for lead in leads:
                try: existing.add(canonical_profile(lead.get("linkedinUrl")))
                except (Blocked,AttributeError): raise Blocked("Unreconciled existing campaign lead")
    if selected_active is None: raise Blocked("Destination status unavailable")
    if selected_active and target.get("active_campaign_send_consent") is not True:
        raise Blocked("Active campaign may send immediately; separate explicit consent required")
    if any(url in existing for url in urls): raise Blocked("Duplicate in target or active V1 campaign; revise shortlist before approval")
    return {"active":selected_active,"campaign_name":campaign.get("campaign_name"),"checked_campaigns":len(found["campaigns"])}
def transfer(call,target,urls,approved_digest,actual_digest,confirm,result_path):
    if approved_digest!=actual_digest or not approved_digest: raise Blocked("Approved CSV digest mismatch")
    state=preflight(call,target,urls)
    if target.get("approved_count")!=len(urls): raise Blocked("Approved count mismatch")
    fingerprint=hashlib.sha256(json.dumps({"target":target,"digest":actual_digest,"active":state["active"]},sort_keys=True).encode()).hexdigest()
    if not confirm(f"Enroll {len(urls)} lead(s) into {target['campaign_id']} using list {target['list_id']}; active={state['active']}. Type ENROLL {fingerprint[:16]}: ", "ENROLL "+fingerprint[:16]):
        raise Blocked("Enrollment rejected; no lead POST")
    if preflight(call,target,urls)!=state: raise Blocked("Destination changed after confirmation")
    result_path=private_output_path(result_path)
    if Path(result_path).exists(): raise Blocked("Receipt already exists; no retry without reconciliation")
    # Reserve a private journal before the first mutation. Each record is flushed and synced.
    fd=os.open(result_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    counts={"accepted":0,"refused":0,"unknown":0,"not_attempted":len(urls)}
    with os.fdopen(fd,"w",encoding="utf-8") as journal:
        def record(value):
            journal.write(json.dumps(value)+"\n"); journal.flush(); os.fsync(journal.fileno())
        record({"fingerprint":fingerprint,"csv_digest":actual_digest,"count":len(urls),"campaign_id":target["campaign_id"]})
        for url in urls:
            record({"profile":url,"state":"attempting"})
            counts["not_attempted"]-=1
            status,response=call("leads",{"linkedin_url":url,"list_id":target["list_id"],"campaign_id":target["campaign_id"]})
            if status==200 and response.get("message")=="success":
                counts["accepted"]+=1; record({"profile":url,"state":"accepted"}); continue
            state="refused" if status in (400,401,403,404) else "unknown"
            counts[state]+=1
            record({"profile":url,"state":state,"http_status":status})
            break  # stop first non-success; 403 not proof of a duplicate; no blind retries
        record({"summary":counts})
    return counts
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="cmd",required=True)
    sub.add_parser("setup",help="Create the blank private key file; never reads an existing key")
    sub.add_parser("status",help="Check local key presence and protection without echo or network")
    key_mode=ap.add_mutually_exclusive_group()
    key_mode.add_argument("--prompt-key",action="store_true",help="Ignore local file and use direct hidden terminal input")
    key_mode.add_argument("--windows-key",action="store_true",help="Opt in to exact manually created Windows Generic Credential")
    d=sub.add_parser("discover"); d.add_argument("output")
    t=sub.add_parser("enroll"); t.add_argument("target"); t.add_argument("csv"); t.add_argument("receipt")
    args=ap.parse_args()
    try:
        if args.cmd=="setup":
            if args.windows_key:
                print(f"Windows Credential Manager: manually add Generic Credential target {WINDOWS_TARGET}, username {WINDOWS_USERNAME}, password your V1 API key. No vault action was performed.")
                return
            path,status=initialize()
            print(f"{status}: {path}")
            return
        if args.cmd=="status":
            configured=False if args.prompt_key else bool(read_windows_key() if args.windows_key else resolve_key())
            print("V1 key configured locally (not authenticated with API)." if configured else "V1 key not configured. Complete the private local file first.")
            return
        key=None if args.prompt_key else (read_windows_key() if args.windows_key else resolve_key())
        if args.windows_key and not key:
            raise Blocked("Windows credential not configured; manually add the exact named generic credential first")
        if not key and sys.stdin.isatty():
            import getpass, warnings
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error",getpass.GetPassWarning)
                    key=key_value(getpass.getpass("V1 API key (hidden; local terminal only): "))
            except (EOFError,KeyboardInterrupt,getpass.GetPassWarning):
                key=None
        if not key:
            raise Blocked("V1 key missing; run setup and fill the local file yourself, or use --prompt-key in your terminal")
        call=lambda route,payload: request(key,route,payload)
        if args.cmd=="discover":
            private_write(args.output,json.dumps(discover(call),indent=2))
            print("Private destination discovery saved.")
        else:
            if not sys.stdin.isatty(): raise Blocked("Enrollment requires direct interactive terminal")
            target=json.loads(Path(args.target).read_text())
            urls,digest=candidate_rows(args.csv,target.get("source_sender_id"))
            result=transfer(call,target,urls,target.get("approved_csv_sha256"),digest,lambda prompt,expected:input(prompt)==expected,args.receipt)
            print(json.dumps(result))
            if result["refused"] or result["unknown"]: sys.exit(3)
    except (ValueError,OSError,KeyError,TypeError) as e:
        print("Blocked: "+(str(e) if isinstance(e,Blocked) else "invalid local input or API response"),file=sys.stderr); sys.exit(2)
if __name__=="__main__": main()
