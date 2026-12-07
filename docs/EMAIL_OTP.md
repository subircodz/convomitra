# Email OTP implementation notes

The invite-only account gateway will use password verification followed by a
six-digit email OTP. The new `EmailOtpStore` provides one active challenge per
account, a five-minute default expiry, single-use verification, a five-attempt
limit, a 60-second resend cooldown, and HMAC-SHA256 code hashes using a
server-only `CONVOMITRA_OTP_PEPPER` secret of at least 32 characters.

Email delivery uses Python's standard-library SMTP client. Configure
`CONVOMITRA_SMTP_HOST`, `CONVOMITRA_SMTP_PORT`, `CONVOMITRA_SMTP_USERNAME`,
`CONVOMITRA_SMTP_PASSWORD`, `CONVOMITRA_SMTP_FROM`, and
`CONVOMITRA_SMTP_SECURITY` (`ssl` or `starttls`). No paid SDK or external
dependency is introduced. SMTP provider quotas and free-tier availability are
provider-specific. The gateway must create a session only after password and
OTP verification, and must cancel the challenge if email delivery fails.

This is an authentication primitive, not a completed login flow. The existing
account store and dashboard HTTP routes still need email fields, OTP integration,
rate limiting, secure cookies, CSRF/Origin checks, and browser screens before
public access is safe. Do not deploy or invite users yet.
