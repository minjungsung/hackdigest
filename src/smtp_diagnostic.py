"""Check SMTP authentication without sending messages or exposing replies."""

import os
import re
import smtplib
import ssl
import sys


def main() -> int:
    sender = os.environ.get("EMAIL_FROM", "")
    password = os.environ.get("EMAIL_APP_PASSWORD", "")
    mechanism = os.environ.get("AUTH_METHOD", "PLAIN")
    if mechanism not in {"PLAIN", "LOGIN"}:
        print("SMTP_DIAGNOSTIC status=unsupported-mechanism")
        return 1
    if not sender or not password:
        print("SMTP_DIAGNOSTIC status=missing-configuration")
        return 1
    # Report only formatting facts, never credentials or their fingerprints.
    print(
        "SMTP_CONFIGURATION "
        f"sender_trimmed={str(sender == sender.strip()).lower()} "
        f"sender_shape_valid={str(sender.count('@') == 1 and not any(c.isspace() for c in sender)).lower()} "
        f"app_password_length={len(password)} "
        f"app_password_ascii_letters={str(password.isascii() and password.isalpha()).lower()} "
        f"app_password_has_whitespace={str(any(c.isspace() for c in password)).lower()}"
    )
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
        if mechanism not in server.esmtp_features.get("auth", "").split():
            print("SMTP_DIAGNOSTIC stage=auth status=unsupported-mechanism")
            return 1
        stage = "auth"
        # A single advertised method preserves the rejection that login() can
        # hide when its fallback tries another method on a closed connection.
        if mechanism == "PLAIN":
            code, _ = server.auth("PLAIN", lambda challenge=None: f"\0{sender}\0{password}")
        else:
            server.user = sender
            server.password = password
            code, _ = server.auth("LOGIN", server.auth_login, initial_response_ok=False)
        print(f"SMTP_DIAGNOSTIC stage={stage} status=accepted smtp_code={code}")
        return 0
    except smtplib.SMTPResponseException as error:
        # Classify known instructions without exposing response text or URLs.
        reply = error.smtp_error.decode("ascii", errors="ignore").lower()
        enhanced_match = re.search(r"\b[245]\.[0-9]{1,3}\.[0-9]{1,3}\b", reply)
        enhanced_code = enhanced_match.group(0) if enhanced_match else "unknown"
        if "application-specific password" in reply or "app password" in reply:
            reason = "app-password-required"
        elif "web browser" in reply:
            reason = "browser-login-required"
        elif "account has been disabled" in reply or "account is disabled" in reply:
            reason = "account-disabled"
        elif "username and password not accepted" in reply:
            reason = "credentials-rejected"
        else:
            reason = "unclassified"
        print(
            f"SMTP_DIAGNOSTIC stage={stage} status=rejected smtp_code={error.smtp_code} "
            f"enhanced_code={enhanced_code} reason={reason} "
            f"bad_credentials_hint={str('badcredentials' in reply).lower()} "
            f"invalid_second_factor_hint={str('invalidsecondfactor' in reply).lower()}"
        )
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
