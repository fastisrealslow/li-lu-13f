import unittest
from unittest.mock import patch
import update_status as u

class HistoricalSourceStatus(unittest.TestCase):
    def setUp(self):
        self.data = {"runs":[{"steps":{}}]}
        self.patches = [patch.object(u,"load",side_effect=lambda:self.data),
                        patch.object(u,"save"),patch.dict(u.os.environ,{"TRACK_RUN_STATUS":"1"})]
        for p in self.patches: p.start()
        self.addCleanup(lambda:[p.stop() for p in reversed(self.patches)])
    def record(self, periods, kind, message, status="warn", owner="akre"):
        u.record_historical_source_notice("akre_greenberg_13f", owner, "2026 Q3", "2026 Q2", periods, kind, message, status)
    def step(self):
        return self.data["runs"][0]["steps"]["akre_greenberg_13f"]
    def test_old_scopes_and_both_messages_survive_ok_wrapper(self):
        a="SEC 增补申报未通过核验，保留已验证数据：2016 Q4"
        b="akre 历史缺 1 季（2000 Q4）：已补查SEC历史索引，仍无可用原始持仓报告；不作零持仓"
        self.record(["2016 Q4"],"amendment",a)
        self.record(["2000 Q4"],"gap",b,"info")
        u.update_step("akre_greenberg_13f","ok")
        self.assertEqual(self.step()["status"],"warn")
        self.assertEqual(self.step()["msg"],a+"；"+b)
        self.assertEqual(len(self.step()["historicalNotices"]),2)
        self.assertEqual(self.step()["historicalNotices"][0]["latestQuarter"],"2026 Q3")
    def test_latest_prior_unknown_and_mixed_stay_warnings(self):
        for periods in (["2026 Q3"],["2026 Q2"],["?"],["2016 Q4","2026 Q3"],[]):
            self.data["runs"][0]["steps"]={}
            self.record(periods,"amendment","not independently historical","info")
            self.assertEqual(self.step()["status"],"warn")
            self.assertEqual(self.step()["historicalNotices"],[])
    def test_historical_info_before_generic_warning_not_dropped(self):
        self.record(["2000 Q4"],"gap","older gap","info")
        u.record_source_warning("akre_greenberg_13f","latest query failed")
        self.assertEqual(self.step()["msg"],"older gap；latest query failed")
        self.assertEqual(self.step()["status"],"warn")
    def test_failure_not_overwritten_by_historical_notice(self):
        u.update_step("akre_greenberg_13f","fail","failed")
        self.record(["2000 Q4"],"gap","older gap")
        self.assertEqual(self.step()["status"],"fail")
        self.assertIn("failed",self.step()["msg"])
if __name__=="__main__":unittest.main()
