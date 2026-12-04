import unittest
from extract import fields

class Extraction(unittest.TestCase):
    def test_ownership(self):
        p = fields(["Abstract—We introduce TestNet, a framework for scoring. We compare against BERT.\nIndex Terms—ranking, retrieval.\n1. Introduction"], {}, "example")
        self.assertEqual(p["model"], "TestNet")
        self.assertEqual(p["keywords"], "ranking · retrieval")
        self.assertNotIn("Index Terms", p["abstract"])
    def test_dates_and_baseline(self):
        p = fields(["Abstract. We evaluate BERT on news.\nKeywords: news\n1 Introduction\nReceived 12 May 2023. Accepted 14 June 2023."], {}, "example")
        self.assertFalse(p["model"])
        self.assertFalse(p["published"])

    def test_read_conference_header_and_replace_placeholder_title(self):
        p = fields([
            "2021 IEEE Example Signal Processing Symposium (ESPS)\n"
            "A MODEL FOR ANALYSIS OF EEG\n"
            "USING DEEP LEARNING\n"
            "R. Author and L. Author\n"
            "Abstract—The paper evaluates two models.\n"
            "I. Introduction"
        ], {"/Title": "untitled"}, "download")
        self.assertEqual(p["title"], "A MODEL FOR ANALYSIS OF EEG USING DEEP LEARNING")
        self.assertEqual(p["journal"], "2021 IEEE Example Signal Processing Symposium (ESPS)")
        self.assertEqual(p["venue_kind"], "conference")
        self.assertEqual(p["published"], "会议年份 2021")

    def test_conference_in_references_is_not_used_as_venue(self):
        p = fields(["Abstract—We evaluate a baseline.\n1. Introduction",
                    "References\n[1] 2019 IEEE Example Conference"], {}, "example")
        self.assertFalse(p["journal"])

    def test_publication_date_is_not_taken_from_discussion(self):
        p = fields(["Abstract—An earlier benchmark was\npublished on 15 March 2019.\nI. Introduction"],
                   {}, "example")
        self.assertFalse(p["published"])

    def test_keywords_stop_at_any_numbered_section(self):
        p = fields(["Abstract—We evaluate a baseline.\nKeywords: sequence, model\n4. Methods\nOther text."],
                   {}, "example")
        self.assertEqual(p["keywords"], "sequence · model")

    def test_named_model_takes_precedence_over_earlier_unnamed_claims(self):
        p = fields(["Abstract—We present empirical results. We propose a lightweight feature module.\nI. Introduction",
                    "3. Proposed Method\nBased on this module, we establish an efficient neural architecture, namely, "
                    "ExampleNet as shown in Fig. 1."],
                   {}, "example")
        self.assertEqual(p["model"], "ExampleNet")
        self.assertEqual(p["page"], 2)
        self.assertTrue(p["evidence"].startswith("Based on this module"))
        self.assertTrue(p["evidence"].endswith("Fig. 1."))

    def test_model_lookup_stops_when_references_start(self):
        p = fields(["Abstract—We evaluate a baseline.\nI. Introduction", "References\n[1] Example author.",
                    "[2] We propose OtherNet, a new network."], {}, "example")
        self.assertFalse(p["model"])
