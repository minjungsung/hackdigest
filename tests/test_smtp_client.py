"""Offline coverage for pre-delivery SMTP recovery and permanent failures."""

import smtplib
import ssl
import unittest
from unittest.mock import Mock, patch

from src.smtp_client import connect_gmail


class SMTPConnectionTests(unittest.TestCase):
    def test_recovers_after_both_transports_disconnect_during_login(self):
        disconnected = smtplib.SMTPServerDisconnected("Connection closed")
        first_ssl = Mock()
        first_ssl.login.side_effect = disconnected
        first_tls = Mock()
        first_tls.login.side_effect = disconnected
        recovered = Mock()
        with patch("src.smtp_client.smtplib.SMTP_SSL", side_effect=[first_ssl, recovered]), \
             patch("src.smtp_client.smtplib.SMTP", return_value=first_tls), \
             patch("src.smtp_client.time.sleep") as sleep:
            self.assertIs(connect_gmail("sender@example.org", "placeholder"), recovered)
        first_ssl.close.assert_called_once()
        first_tls.close.assert_called_once()
        first_tls.starttls.assert_called_once()
        sleep.assert_called_once_with(5)
        for server in (first_ssl, first_tls, recovered):
            server.send_message.assert_not_called()

    def test_permanent_authentication_failure_stops_without_fallback(self):
        rejected = Mock()
        rejected.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Rejected")
        with patch("src.smtp_client.smtplib.SMTP_SSL", return_value=rejected), \
             patch("src.smtp_client.smtplib.SMTP") as fallback, \
             patch("src.smtp_client.time.sleep") as sleep:
            with self.assertRaises(smtplib.SMTPAuthenticationError):
                connect_gmail("sender@example.org", "placeholder")
        rejected.close.assert_called_once()
        fallback.assert_not_called()
        sleep.assert_not_called()

    def test_transient_authentication_response_can_recover_over_verified_tls(self):
        busy = Mock()
        busy.login.side_effect = smtplib.SMTPAuthenticationError(454, b"Try later")
        recovered = Mock()
        with patch("src.smtp_client.smtplib.SMTP_SSL", return_value=busy), \
             patch("src.smtp_client.smtplib.SMTP", return_value=recovered):
            self.assertIs(connect_gmail("sender@example.org", "placeholder"), recovered)
        busy.close.assert_called_once()
        self.assertIsInstance(recovered.starttls.call_args.kwargs["context"], ssl.SSLContext)

    def test_exhausted_connections_are_bounded_and_closed(self):
        failed = Mock()
        failed.login.side_effect = smtplib.SMTPServerDisconnected("Connection closed")
        with patch("src.smtp_client.smtplib.SMTP_SSL", return_value=failed) as secure, \
             patch("src.smtp_client.smtplib.SMTP", return_value=failed) as fallback, \
             patch("src.smtp_client.time.sleep") as sleep:
            with self.assertRaises(smtplib.SMTPServerDisconnected):
                connect_gmail("sender@example.org", "placeholder")
        self.assertEqual(secure.call_count, 3)
        self.assertEqual(fallback.call_count, 3)
        self.assertEqual(failed.close.call_count, 6)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [5, 10])
        failed.send_message.assert_not_called()

    def test_certificate_failure_never_falls_back(self):
        with patch("src.smtp_client.smtplib.SMTP_SSL", side_effect=ssl.SSLCertVerificationError("Untrusted")), \
             patch("src.smtp_client.smtplib.SMTP") as fallback:
            with self.assertRaises(ssl.SSLCertVerificationError):
                connect_gmail("sender@example.org", "placeholder")
        fallback.assert_not_called()
