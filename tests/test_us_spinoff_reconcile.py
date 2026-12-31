import unittest
from spinoff_events import normalize,validate_events
from us_spinoff_reconcile import merger_only

def company(t,cik,name,proofs,anns=None):
    return {"ticker":t,"cik":cik,"name":name,"type":"spinoff","filingEvidence":proofs,
            "announcements":anns if anns is not None else [{"date":p["date"],"title":p.get("title","filing"),"url":p["url"],"adsh":p.get("accession")} for p in proofs]}
def proof(cik,accession,name,quote="distribution by KBR to holders of KBR common stock",status="announced"):
    return {"url":"https://www.sec.gov/Archives/edgar/data/"+cik+"/"+accession.replace("-","")+"/a.htm",
            "accession":accession,"date":"2026-12-16","status":status,"quote":quote,"targetName":name,"identityQuote":name,"identityKind":"entity","identityVersion":5}
class USReconcileTests(unittest.TestCase):
    def test_kbr_parent_and_child_are_one_dossier_preserve_originals(self):
        p=proof("1357615","0001140361-26-048343","")
        c=proof("2101664","0001140361-26-048341","Trinzic, Inc")
        data={"companies":[company("KBR","1357615","KBR Inc",[p]),company("TZIC","2101664","Trinzic Inc",[c])]}
        out=normalize(data,"us");validate_events(out)
        self.assertEqual(len(out["companies"]),2)
        self.assertEqual(len(out["events"]),1)
        e=out["events"][0]
        self.assertEqual((e["parentTicker"],e["targetTicker"],e["status"]),("KBR","TZIC","approved"))
        self.assertEqual(e["distributionRatio"]["parentShares"],2)
        self.assertEqual(e["dates"]["distributionDate"]["kind"],"scheduled")
        self.assertEqual(e["dates"]["distributionDate"]["date"],"2027-01-04")
        self.assertTrue(any("/2101664/" in a["url"] for a in e["announcements"]))
        self.assertFalse(any("/1357615/000114036126048341/" in a["url"] for a in e["announcements"]))
    def test_merger_scope_excludes_one_filing_not_other_company_events(self):
        b=proof("1782303","0001193125-26-507016","")
        unrelated=proof("1782303","0001193125-26-555555","Distinct Business")
        out=normalize({"companies":[company("BOLD","1782303","Serapha Bio",[b,unrelated])]},"us");validate_events(out)
        self.assertEqual(len(out["events"]),1);self.assertEqual(out["events"][0]["targetName"],"Distinct Business")
        self.assertEqual(len(out["companies"][0]["filingEvidence"]),2)
        self.assertTrue(merger_only("We consummated the previously announced acquisition. Each share was converted into the right to receive shares."))
        self.assertFalse(merger_only("We completed the acquisition and reverse stock split. We completed the spin-off."))
    def test_actual_later_completion_not_overridden_by_old_approved_anchor(self):
        p=proof("1357615","0001140361-27-000001","Trinzic Inc",status="completed");p["date"]="2027-01-04"
        out=normalize({"companies":[company("KBR","1357615","KBR, Inc",[p])]},"us",now="2027-01-05T00:00:00Z")
        self.assertEqual(out["events"][0]["status"],"completed")
    def test_future_child_link_requires_unique_explicit_parent(self):
        p=proof("1000001","0001000001-26-000001","Real Child Inc",quote="planned distribution")
        c=proof("1000002","0001000002-26-000001","Real Child Inc",quote="distribution of shares by PARENT to its holders")
        a=company("PARENT","1000001","Parent Corp",[p]);b=company("CHILD","1000002","Real Child Inc",[c])
        out=normalize({"companies":[a,b]},"us");validate_events(out)
        self.assertEqual(len(out["events"]),1);self.assertEqual(out["events"][0]["targetTicker"],"CHILD")
        c["quote"]="distribution to its holders"
        out=normalize({"companies":[a,b]},"us")
        self.assertEqual(len(out["events"]),2)
if __name__=="__main__":unittest.main()
