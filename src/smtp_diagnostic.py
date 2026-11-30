"""Check SMTP authentication without sending messages or exposing replies."""

import os
import smtplib
import ssl
import sys


def main() -> int:
    sender = os.environ.get("EMAIL_FROM", "")
    password = os.environ.get("EMAIL_APP_PASSWORD", "")
    if not sender or not password:
        print("SMTP_DIAGNOSTIC status=missing-configuration")
        return 1
    server = None
    stage = "connect"
    try:
        server = smtplib.SMTP_SSL(
            "smtp.gmail.com", 465, timeout=30, context=ssl.create_default_context(),
        )
        stage = "ehlo"
        code, _ = server.ehlo()
        if code != 250:
            print(f"SMTP_DIAGNOSTIC stage={stage} status=failed smtp_code={code}")
            return 1
        if "PLAIN" not in server.esmtp_features.get("auth", "").split():
            print("SMTP_DIAGNOSTIC stage=auth status=unsupported-mechanism")
            return 1
        stage = "auth"
        # A single advertised method preserves the rejection that login() can
        # hide when its fallback tries another method on a closed connection.
        code, _ = server.auth("PLAIN", lambda challenge=None: f"\0{sender}\0{password}")
        print(f"SMTP_DIAGNOSTIC stage={stage} status=accepted smtp_code={code}")
        return 0
    except smtplib.SMTPResponseException as error:
        print(f"SMTP_DIAGNOSTIC stage={stage} status=rejected smtp_code={error.smtp_code}")
        return 1
    except Exception as error:
        print(f"SMTP_DIAGNOSTIC stage={stage} status=failed error_type={type(error).__name__}")
        return 1
    finally:
        if server is not None:
            try:
                server.close()
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
