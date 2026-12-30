import csv, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"skills/sales-nav-bridge/scripts"))
from bridge import Blocked, search_plan, people_url, export, canonical_profile, verified_v2_export, private_output_path
from v1 import transfer, candidate_rows, discover, request

URL="https://www.linkedin.com/sales/search/people?query="+quote("(filters:List((type:RELATIONSHIP_EXAMPLE,values:List((id:opaque,selectionType:INCLUDED)))))",safe="()")+"&viewAllFilters=true"
# RELATIONSHIP_EXAMPLE is an intentionally synthetic opaque token, not a LinkedIn grammar claim.
PLAN=dict(company_id="company-example",workspace_id="workspace-example",sender_id="sender-example",source_sender_id="sender-example",market="UK",language="English",offer="sample",reviewer="team owner",count=10,degree="2nd",source="url",url=URL,source_identity_confirmed=True,filters_confirmed=True)
PROV=dict(workspace_id="workspace-example",sender_id="sender-example",list_id="source-list",import_id="import-example",review_status="resolved")
TARGET=dict(campaign_id="camp-example",list_id="target-list",sender_url="https://www.linkedin.com/in/example-sender",source_sender_id="sender-example",workspace_name="Example workspace",sender_mapping_confirmed_in_v1_ui=True,workspace_confirmed_in_v1_ui=True,source_sender_match_confirmed=True,cross_version_duplicate_review_confirmed=True,approved_count=2,active_campaign_send_consent=False)
def row(slug,**kw):
    return dict(id=slug,linkedin_profile_url="https://www.linkedin.com/in/"+slug,list_id="source-list",status="not_contacted_yet",**kw)
class API:
    def __init__(self,active=False,existing=(),write=(200,{"message":"success"})):
        self.active=active; self.existing=existing; self.write=write;self.posts=[];self.calls=[]
    def __call__(self,route,body):
        self.calls.append((route,body))
        if route=="campaigns/lists":return 200,{"data":[{"campaign_id":"camp-example","campaign_name":"Sample"}]}
        if route=="contacts/lists":return 200,{"data":[{"id":"target-list","name":"Sample"}]}
        if route=="senders/lists":return 200,{"data":[{"linkedin_url":TARGET["sender_url"],"full_name":"Sample sender"}]}
        if route=="campaigns/status":return 200,{"data":{"campaign_name":"Sample","is_active":self.active}}
        if route=="campaigns/leads":return 200,{"data":[{"linkedinUrl":x,"name":"Sample"} for x in self.existing]}
        if route=="leads":
            self.posts.append(body)
            return self.write if len(self.posts)==2 else (200,{"message":"success"})
        raise AssertionError("Unexpected route")
class TestBridge(unittest.TestCase):
    def setUp(self):
        # Some hosted test runners mount synthetic Git markers at the system
        # temporary directory or its ancestors. Ignore only those exact
        # fixture-container markers in tests; nested real repo markers still
        # trigger the production guard. Runtime code is never patched.
        temp=Path(tempfile.gettempdir()).resolve()
        markers={p / ".git" for p in (temp,*temp.parents)}
        original=Path.exists
        def exists(path):
            return False if path in markers else original(path)
        fixture_patch=patch.object(Path,"exists",exists)
        fixture_patch.start()
        self.addCleanup(fixture_patch.stop)
    def test_output_repository_guard(self):
        with tempfile.TemporaryDirectory() as d:
            nested=Path(d)/"example-repo"
            nested.mkdir(); (nested/".git").mkdir()
            with self.assertRaises(Blocked): private_output_path(nested/"private.csv")
        with self.assertRaises(Blocked): private_output_path(ROOT/"skills/sales-nav-bridge/private.csv")
    def test_direct_exact(self):self.assertEqual(search_plan(PLAN),(URL,10))
    def test_wrong_host(self):
        with self.assertRaises(Blocked):people_url(URL.replace("www.linkedin.com","www.linkedin.com.evil.example"))
    def test_wrong_type(self):
        with self.assertRaises(Blocked):people_url(URL.replace("/people","/company"))
    def test_malformed(self):
        for u in [URL.replace("query=","missing="), URL+"&query=x", URL+"%XX", URL+"&access_token=sample", URL.replace("https://","http://")]:
            with self.subTest(url=u), self.assertRaises(Blocked):people_url(u)
    def test_ambiguous(self):
        with self.assertRaises(Blocked):search_plan(dict(PLAN,sender_id=""))
    def test_mismatch(self):
        with self.assertRaises(Blocked):search_plan(dict(PLAN,source_sender_id="different"))
    def test_confirmation_required(self):
        with self.assertRaises(Blocked):search_plan(dict(PLAN,filters_confirmed=False))
    def test_degree_unsupported(self):
        with self.assertRaises(Blocked):search_plan(dict(PLAN,source="builder",degree="3rd+"))
    def test_builder(self):
        u,n=search_plan(dict(PLAN,source="builder",degree="any",spec={"filters":[{"type":"CURRENT_TITLE","values":[{"text":"Founder"}]},{"type":"POSTED_ON_LINKEDIN","toggle":True}]}))
        self.assertIn("CURRENT_TITLE",u);self.assertIn("POSTED_ON_LINKEDIN",u);self.assertEqual(n,10)
    def test_export_dedupe_formula(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"leads.csv"
            result=export([row("Example",headline="=test formula"),row("example/?ref=sample"),row("other",phone="+123"),dict(row("skip"),status="do_not_contact")],p,PROV)
            self.assertEqual((result["exported"],result["duplicate"],result["rejected"]),(2,1,1))
            with p.open() as f: rows=list(csv.DictReader(f))
            self.assertEqual(rows[0]["headline"],"'=test formula");self.assertEqual(rows[1]["phone"],"'+123")
            with self.assertRaises(Blocked): candidate_rows(p,"wrong")
            self.assertEqual(len(candidate_rows(p,"sender-example")[0]),2)
    def test_review_unresolved(self):
        with tempfile.TemporaryDirectory() as d,self.assertRaises(Blocked):export([row("example")],Path(d)/"a.csv",dict(PROV,review_status="pending"))
    def test_read_auth_missing(self):
        with self.assertRaises(Blocked):request("", "campaigns/lists",{})
    def test_no_send_routes(self):
        with self.assertRaises(Blocked):request("sample","campaigns/start",{"campaign_id":"example"})
    def test_duplicate(self):
        api=API(existing=["https://www.linkedin.com/in/example-one"])
        with tempfile.TemporaryDirectory() as d,self.assertRaises(Blocked):transfer(api,TARGET,["https://www.linkedin.com/in/example-one","https://www.linkedin.com/in/example-two"],"digest","digest",lambda *_:True,Path(d)/"receipt")
        self.assertFalse(api.posts)
    def test_user_rejects(self):
        api=API()
        with tempfile.TemporaryDirectory() as d,self.assertRaises(Blocked):transfer(api,TARGET,["https://www.linkedin.com/in/example-one","https://www.linkedin.com/in/example-two"],"digest","digest",lambda *_:False,Path(d)/"receipt")
        self.assertFalse(api.posts)
    def test_active_no_consent(self):
        api=API(active=True)
        with tempfile.TemporaryDirectory() as d,self.assertRaises(Blocked):transfer(api,TARGET,["https://www.linkedin.com/in/example-one","https://www.linkedin.com/in/example-two"],"digest","digest",lambda *_:True,Path(d)/"receipt")
        self.assertFalse(api.posts)
    def test_partial_failure(self):
        for status in (403,500,0):
            api=API(write=(status,{}))
            with tempfile.TemporaryDirectory() as d:
                path=Path(d)/"receipt"
                result=transfer(api,TARGET,["https://www.linkedin.com/in/example-one","https://www.linkedin.com/in/example-two"],"digest","digest",lambda *_:True,path)
                self.assertEqual(result["accepted"],1);self.assertEqual(result["refused" if status==403 else "unknown"],1)
                self.assertIn("attempting",path.read_text())
                self.assertEqual(len(api.posts),2)
    def test_direct_end_to_end(self):
        # V2 is the live MCP integration managed by Claude; this is the deterministic
        # boundary test using simulated completed import/review, export, discovery, consent, transfer.
        validated,count=search_plan(PLAN); self.assertEqual(validated,URL)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"leads.csv"
            envelope={"provenance":PROV,"rows":[row("example-one"),row("example-two")],"progress":{"id":PROV["import_id"],"listId":PROV["list_id"],"linkedinAccountId":PROV["sender_id"],"importMethod":"search_url","status":"completed","error":None,"stats":{"pending":0,"added":2}},"review":{"collectionFinished":True,"stats":{"pending":0},"candidates":[]},"list_total_count":2,"pagination_complete":True,"embedded_export_csv":"LinkedIn profile URL,headline\nhttps://www.linkedin.com/in/example-one,Founder\nhttps://www.linkedin.com/in/example-two,CEO\n","embedded_profile_header":"LinkedIn profile URL","embedded_export_metadata":{"rowCount":2}}
            rows,prov=verified_v2_export(envelope)
            self.assertEqual(rows[0]["v2_export_headline"],"Founder")
            with self.assertRaises(Blocked):verified_v2_export(dict(envelope,embedded_profile_header="not observed"))
            with self.assertRaises(Blocked):verified_v2_export(dict(envelope,pagination_complete=False))
            with self.assertRaises(Blocked):verified_v2_export(dict(envelope,progress=dict(envelope["progress"],status="processing")))
            with self.assertRaises(Blocked):verified_v2_export(dict(envelope,review=dict(envelope["review"],candidates=[{"leadId":"sample"}])))
            stats=export(rows,p,prov)
            urls,digest=candidate_rows(p,PLAN["sender_id"])
            self.assertEqual(stats["sha256"],digest)
            api=API(); self.assertEqual(len(discover(api)["campaigns"]),1)
            results=transfer(api,TARGET,urls,digest,digest,lambda *_:True,Path(d)/"receipt")
            self.assertEqual(results,{"accepted":2,"refused":0,"unknown":0,"not_attempted":0})
            self.assertTrue(all(r in ("campaigns/lists","contacts/lists","senders/lists","campaigns/status","campaigns/leads","leads") for r,_ in api.calls))
if __name__=="__main__":unittest.main()
