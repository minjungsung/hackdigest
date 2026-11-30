"""Establish Gmail SMTP sessions with bounded retries before delivery starts."""

import logging
import smtplib
import ssl
import time

logger = logging.getLogger(__name__)


def _close(server: smtplib.SMTP | None) -> None:
    if server is not None:
        try:
            server.close()
        except OSError:
            pass


def connect_gmail(from_email: str, app_password: str) -> smtplib.SMTP:
    """Retry transient connection/authentication failures, never message sends.

    Permanent authentication errors and certificate failures stop immediately.
    Both transports require verified TLS before credentials are supplied.
    """
    context = ssl.create_default_context()
    last_error: Exception | None = None
    for attempt in range(3):
        for use_ssl in (True, False):
            server = None
            try:
                if use_ssl:
                    server = smtplib.SMTP_SSL(
                        "smtp.gmail.com", 465, timeout=30, context=context,
                    )
                else:
                    server = smtplib.SMTP("smtp.gmail.com", 587, timeout=30)
                    server.starttls(context=context)
                code, _ = server.ehlo()
                if code != 250:
                    raise smtplib.SMTPHeloError(code, b"Gmail EHLO rejected")
                if "PLAIN" not in server.esmtp_features.get("auth", "").split():
                    raise smtplib.SMTPException("Gmail did not advertise AUTH PLAIN")
                try:
                    # login() may mask a rejection by trying another mechanism
                    # after Gmail closes the connection. Use one advertised method.
                    server.auth("PLAIN", lambda challenge=None: f"\0{from_email}\0{app_password}")
                except smtplib.SMTPResponseException as error:
                    # Preserve the numeric rejection without logging response
                    # text, which may contain an account-verification URL.
                    raise smtplib.SMTPAuthenticationError(
                        error.smtp_code, b"Gmail authentication rejected",
                    ) from None
                return server
            except ssl.SSLCertVerificationError:
                _close(server)
                raise
            except smtplib.SMTPResponseException as error:
                _close(server)
                if not 400 <= error.smtp_code < 500:
                    raise
                last_error = error
            except smtplib.SMTPServerDisconnected as error:
                _close(server)
                last_error = error
            except smtplib.SMTPException:
                # SMTPException inherits OSError; protocol failures must not be
                # mistaken for transient socket errors.
                _close(server)
                raise
            except OSError as error:
                _close(server)
                last_error = error
            except Exception:
                _close(server)
                raise
            logger.warning(
                "Gmail SMTP session failed before delivery (%s, attempt %d/3, %s).",
                "SSL" if use_ssl else "STARTTLS", attempt + 1,
                type(last_error).__name__,
            )
        if attempt < 2:
            time.sleep(5 * (attempt + 1))
    assert last_error is not None
    raise last_error
