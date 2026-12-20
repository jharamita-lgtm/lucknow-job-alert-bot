import os
import unittest
from unittest.mock import patch

import bot


class TestLucknowJobAlertBot(unittest.TestCase):
    def test_normalize_url_strips_tracking(self):
        a = "https://www.naukri.com/job-listings-solar-tech-123/?utm_source=email&ref=abc"
        b = "https://www.naukri.com/job-listings-solar-tech-123"
        self.assertEqual(bot.normalize_url(a), bot.normalize_url(b))

    def test_classify_four_categories(self):
        self.assertEqual(
            bot.classify_category("Rooftop Solar Technician fresher Lucknow"),
            "Rooftop Solar",
        )
        self.assertEqual(
            bot.classify_category("Inverter & UPS Field Service Engineer Lucknow"),
            "Electronics / Inverter / UPS / Biomedical Field Service",
        )
        self.assertEqual(
            bot.classify_category("Biomedical Equipment Trainee Lucknow"),
            "Electronics / Inverter / UPS / Biomedical Field Service",
        )
        self.assertEqual(
            bot.classify_category("CCTV & Biometric Security Technician Gomti Nagar"),
            "CCTV & Security Technician",
        )
        self.assertEqual(
            bot.classify_category("Back Office Executive day shift Lucknow"),
            "Back-Office / Operations Support",
        )

    def test_extract_area(self):
        self.assertEqual(
            bot.extract_area("Solar Technician in Gomti Nagar Extension, Lucknow"),
            "Gomti Nagar Extension, Lucknow",
        )
        self.assertEqual(
            bot.extract_area("CCTV installer needed in Alambagh"),
            "Alambagh, Lucknow",
        )
        self.assertEqual(bot.extract_area("Job in Lucknow"), "Lucknow")

    def test_relevance_filters_night_shift_and_senior(self):
        self.assertTrue(bot.is_relevant_lucknow_fresher("Solar Technician fresher Gomti Nagar Lucknow 0-1 yrs"))
        self.assertFalse(bot.is_relevant_lucknow_fresher("Back office executive night shift Lucknow"))
        self.assertFalse(bot.is_relevant_lucknow_fresher("Senior Solar Engineer 6+ years Lucknow"))
        self.assertFalse(bot.is_relevant_lucknow_fresher("CCTV Technician fresher Mumbai"))

    def test_parse_rss_xml(self):
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Test</title>
          <item>
            <title>Rooftop Solar Installer - SuryaTech Pvt Ltd - Gomti Nagar Lucknow - Naukri</title>
            <link>https://www.naukri.com/job-listings-101?utm_source=gn</link>
            <description>Fresher day shift role in Gomti Nagar, Lucknow</description>
            <source>Naukri</source>
          </item>
          <item>
            <title>Back Office Executive - Night Shift - Lucknow</title>
            <link>https://www.indeed.com/viewjob?jk=999</link>
            <description>US shift back office role</description>
          </item>
        </channel></rss>"""
        jobs = bot.parse_rss_xml(xml, default_category="Auto", source_label="TestRSS")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].category, "Rooftop Solar")
        self.assertEqual(jobs[0].area, "Gomti Nagar, Lucknow")
        self.assertIn("SuryaTech", jobs[0].company)

    def test_parse_alert_email(self):
        html_body = """
        <html><body>
          <a href="https://www.naukri.com/job-listings-cctv-tech-lucknow-202?src=mail">
            CCTV Technician - SecureVision Pvt Ltd - Indira Nagar Lucknow
          </a>
          <a href="https://www.naukri.com/unsubscribe?id=1">Unsubscribe</a>
        </body></html>
        """
        jobs = bot.parse_alert_email(
            subject="New CCTV Technician jobs in Lucknow",
            sender="jobs@naukri.com",
            html_body=html_body,
            text_body="",
        )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].category, "CCTV & Security Technician")
        self.assertEqual(jobs[0].area, "Indira Nagar, Lucknow")
        self.assertEqual(jobs[0].source, "Naukri (Gmail)")

    def test_deduplication(self):
        j1 = bot.Job("Solar Tech", "A", "Lucknow", "Rooftop Solar", "https://example.com/j1?utm_source=a", "RSS")
        j2 = bot.Job("Solar Tech", "A", "Lucknow", "Rooftop Solar", "https://example.com/j1?utm_source=b", "RSS")
        j3 = bot.Job("CCTV Tech", "B", "Lucknow", "CCTV & Security Technician", "https://example.com/j2", "RSS")
        sent = {j1.job_id: {"sent_at": "2026-12-20T00:00:00Z"}}
        fresh = bot.deduplicate_jobs([j1, j2, j3], sent)
        self.assertEqual([j.title for j in fresh], ["CCTV Tech"])

    def test_notify_falls_back_to_telegram(self):
        job = bot.Job("UPS Technician", "PowerFix", "Alambagh, Lucknow", "Electronics / Inverter / UPS / Biomedical Field Service", "https://example.com/ups", "RSS")
        env = {
            "WHATSAPP_TOKEN": "tok",
            "WHATSAPP_PHONE_NUMBER_ID": "123",
            "WHATSAPP_TO_NUMBER": "919876543210",
            "TELEGRAM_BOT_TOKEN": "tg_tok",
            "TELEGRAM_CHAT_ID": "456",
            "NOTIFY_BOTH": "false",
        }
        with patch.dict(os.environ, env, clear=False), \
             patch.object(bot, "send_whatsapp_message", return_value=False) as mock_wa, \
             patch.object(bot, "send_telegram_message", return_value=True) as mock_tg:
            ok = bot.notify_job(job)
            self.assertTrue(ok)
            mock_wa.assert_called_once()
            mock_tg.assert_called_once()


if __name__ == "__main__":
    unittest.main()
