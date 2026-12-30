#!/usr/bin/env python3
"""Offline helpers. No LinkedIn login, scraping, API calls or automatic enrollment."""
import argparse, csv, hashlib, json, os, re, sys, tempfile
from pathlib import Path
from urllib.parse import urlsplit, unquote, parse_qsl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'upstream' / 'scripts'))
from build_url import build_url

class Blocked(ValueError):
    pass

def uid(value):
    if not isinstance(value, str) or not value.strip():
        raise Blocked("Missing explicit identity")
    return value

def people_url(value):
    if not isinstance(value, str) or not value or len(value) > 32768 or re.search(r"[\s\x00-\x1f\x7f]", value) or re.search(r"%(?![0-9A-Fa-f]{2})",value):
        raise Blocked("Invalid URL format")
    p = urlsplit(value)
    if p.scheme != "https" or p.netloc not in {"www.linkedin.com","linkedin.com"} or p.path != "/sales/search/people" or p.fragment:
        raise Blocked("Expected HTTPS LinkedIn Sales Navigator people-search URL")
    pairs = parse_qsl(p.query, keep_blank_values=True, strict_parsing=True, errors="strict")
    q = [v for k,v in pairs if k=="query"]
    if len(q)!=1 or not q[0].startswith("(") or not q[0].endswith(")") or re.search(r"[\x00-\x1f\x7f]", unquote(q[0])):
        raise Blocked("Missing or malformed Sales Navigator query")
    depth = 0
    for char in q[0]:
        if char=="(": depth += 1
        elif char==")": depth -= 1
        if depth < 0: raise Blocked("Malformed query parentheses")
    if depth != 0 or not any(x in q[0] for x in ("filters:List(", "keywords:")):
        raise Blocked("Malformed or empty search query")
    if any(re.search(r"token|cookie|secret|password|authorization|csrf|api.?key", k, re.I) for k,v in pairs):
        raise Blocked("Credential-like URL parameter; obtain a clean UI search URL")
    return value  # NEVER reconstruct URL or modify filter encoding

def search_plan(plan):
    for key in ("company_id","workspace_id","sender_id","source_sender_id","market","language","offer","reviewer"):
        uid(plan.get(key))
    if plan["sender_id"]!=plan["source_sender_id"]:
        raise Blocked("Search and import sender differ; relationship filters are account-relative")
    count=plan.get("count",10)
    if type(count)!=int or not 1<=count<=10000:
        raise Blocked("Invalid requested count")
    degree=plan.get("degree","any")
    if degree not in ("any","1st","2nd","3rd+"):
        raise Blocked("Use any, 1st, 2nd or 3rd+; third plus is not exactly third")
    if plan.get("source")=="url":
        if plan.get("source_identity_confirmed") is not True or plan.get("filters_confirmed") is not True:
            raise Blocked("Confirm exact sender and UI filters before reusing URL")
        return people_url(plan.get("url")), count
    if plan.get("source")!="builder":
        raise Blocked("Choose url or builder")
    if degree!="any":
        raise Blocked("Degree unsupported by upstream builder. Apply degree in the authorized Sales Navigator UI, copy URL, confirm filters and use url path.")
    spec=plan.get("spec")
    if not isinstance(spec,dict): raise Blocked("Provide builder spec")
    return people_url(build_url(spec)), count

def canonical_profile(value):
    if not isinstance(value,str): raise Blocked("Missing profile URL")
    p=urlsplit(value)
    if p.scheme!="https" or p.netloc not in {"www.linkedin.com","linkedin.com"} or not re.fullmatch(r"/in/[A-Za-z0-9%_.~-]+/?",p.path):
        raise Blocked("Expected public LinkedIn /in/ URL")
    slug=unquote(p.path.strip("/").split("/")[1],errors="strict")
    if not re.fullmatch(r"[\w.~-]+",slug): raise Blocked("Invalid profile slug")
    return "https://www.linkedin.com/in/"+slug.casefold()

def private_output_path(path):
    path=Path(path).resolve()
    if ROOT in path.parents or any((parent / ".git").exists() for parent in path.parents):
        raise Blocked("Private outputs must live outside the skill and Git repositories")
    return path

def private_write(path, contents):
    path=private_output_path(path)
    if path.exists(): raise Blocked("Output exists; choose a new file")
    if not path.parent.is_dir(): raise Blocked("Create a private output folder first")
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8",newline="") as f: f.write(contents)

def safe_cell(value):
    s="" if value is None else (json.dumps(value,ensure_ascii=False,sort_keys=True) if isinstance(value,(dict,list)) else str(value))
    if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")): return "'"+s
    return s

def export(rows, path, provenance):
    if not isinstance(rows,list): raise Blocked("Rows must be a JSON list")
    for key in ("workspace_id","sender_id","list_id","import_id","review_status"):
        uid(provenance.get(key))
    if provenance["review_status"]!="resolved": raise Blocked("Pending review must resolve first")
    if len(rows)>10000: raise Blocked("Export ceiling exceeded")
    fields={"canonical_profile_url","source_workspace_id","source_sender_id","source_list_id","source_import_id","source_review_status"}
    normalized=[]; seen=set(); rejected=duplicates=0
    for row in rows:
        if not isinstance(row,dict): raise Blocked("Invalid row")
        if row.get("status") != "not_contacted_yet":
            rejected+=1; continue
        if row.get("list_id") != provenance["list_id"]:
            raise Blocked("Unexpected source list")
        try: key=canonical_profile(row.get("linkedin_profile_url"))
        except Blocked: rejected+=1; continue
        if key in seen: duplicates+=1; continue
        seen.add(key)
        entry=dict(row)
        entry.update(canonical_profile_url=key,source_workspace_id=provenance["workspace_id"],source_sender_id=provenance["sender_id"],source_list_id=provenance["list_id"],source_import_id=provenance["import_id"],source_review_status=provenance["review_status"])
        fields.update(entry); normalized.append(entry)
    import io
    out=io.StringIO(newline="")
    writer=csv.DictWriter(out,fieldnames=sorted(fields))
    writer.writeheader()
    for row in normalized: writer.writerow({k:safe_cell(v) for k,v in row.items()})
    content=out.getvalue()
    private_write(path,content)
    return {"received":len(rows),"exported":len(normalized),"duplicate":duplicates,"rejected":rejected,"sha256":hashlib.sha256(content.encode()).hexdigest()}

def verified_v2_export(data):
    """Guard actual live MCP receipts copied into the private local envelope."""
    prov=data["provenance"]; progress=data["progress"]; review=data["review"]
    if not isinstance(progress,dict) or not isinstance(review,dict): raise Blocked("Missing import evidence")
    if progress.get("id")!=prov.get("import_id") or progress.get("listId")!=prov.get("list_id") or progress.get("linkedinAccountId")!=prov.get("sender_id") or progress.get("importMethod")!="search_url":
        raise Blocked("Import receipt identity mismatch")
    stats=progress.get("stats")
    if progress.get("status")!="completed" or progress.get("error") or not isinstance(stats,dict) or stats.get("pending",0)!=0 or review.get("collectionFinished") is not True:
        raise Blocked("Collection incomplete or unresolved")
    if not isinstance(review.get("stats"),dict) or review["stats"].get("pending",0)!=0 or review.get("candidates"):
        raise Blocked("Review is not resolved")
    rows=data["rows"]
    if type(data.get("list_total_count")) is not int or data["list_total_count"]!=len(rows) or data.get("pagination_complete") is not True:
        raise Blocked("List rows and pagination not reconciled")
    if type(stats.get("added")) is not int or stats["added"]!=len(rows):
        raise Blocked("Fresh empty list does not reconcile with added count")
    # get_lead exposes the authoritative snake_case fields. Never infer
    # status or list_id from the query or CSV header.
    for row in rows:
        if not isinstance(row,dict) or not row.get("id") or row.get("list_id")!=prov.get("list_id") or not isinstance(row.get("status"),str) or "linkedin_profile_url" not in row:
            raise Blocked("Missing documented get_lead identity/list/status field")
    # CSV header spelling is not documented; use the exact observed header
    # explicitly confirmed by the operator, with canonical URL reconciliation.
    import io
    resource=data.get("embedded_export_csv")
    header=data.get("embedded_profile_header")
    meta=data.get("embedded_export_metadata")
    if not isinstance(resource,str) or not isinstance(header,str) or not isinstance(meta,dict):
        raise Blocked("Embedded export resource or its exact observed profile header unavailable")
    if len(resource.encode("utf-8"))>8*1024*1024 or meta.get("rowCount")!=len(rows):
        raise Blocked("Export size or row count not confirmed")
    reader=csv.DictReader(io.StringIO(resource,newline=""))
    if not reader.fieldnames or header not in reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames):
        raise Blocked("Export header mapping ambiguous")
    by_url={}
    for entry in reader:
        if None in entry or any(value is None for value in entry.values()):
            raise Blocked("Malformed CSV row")
        url=canonical_profile(entry.get(header))
        if url in by_url: raise Blocked("Duplicate embedded CSV identity")
        by_url[url]=entry
    normalized=[]
    for row in rows:
        url=canonical_profile(row.get("linkedin_profile_url"))
        if url not in by_url: raise Blocked("Stored drawer and CSV identity mismatch")
        entry=dict(row)
        entry.update({"v2_export_"+k:v for k,v in by_url.pop(url).items()})
        normalized.append(entry)
    if by_url: raise Blocked("Embedded CSV contained unexpected identities")
    return normalized,prov

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="cmd",required=True)
    s=sub.add_parser("plan"); s.add_argument("input"); s.add_argument("output")
    e=sub.add_parser("export"); e.add_argument("input"); e.add_argument("output")
    args=ap.parse_args()
    try:
        data=json.loads(Path(args.input).read_text(encoding="utf-8"))
        if args.cmd=="plan":
            url,count=search_plan(data)
            private_write(args.output,json.dumps({"searchUrl":url,"requestedCount":count,"workspaceId":data["workspace_id"],"linkedinAccountId":data["sender_id"],"source":"sales_navigator","moveExisting":False},ensure_ascii=False)+"\n")
            print(json.dumps({"validated":True,"count":count,"url_sha256":hashlib.sha256(url.encode()).hexdigest()}))
        else:
            rows,prov=verified_v2_export(data)
            print(json.dumps(export(rows,args.output,prov)))
    except (ValueError,KeyError,OSError) as exc:
        # Do not echo raw inputs, URLs or filesystem paths.
        print("Blocked: "+(str(exc) if isinstance(exc,Blocked) else "invalid input or unavailable private output"),file=sys.stderr)
        sys.exit(2)
if __name__=="__main__": main()
