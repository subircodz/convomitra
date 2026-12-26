# Security Policy

## Supported versions

CONVOMITRA is experimental software. No release is currently designated production-ready or covered by a long-term security-support commitment.

Security reports are welcome for the latest commit on the default branch. Older commits and experimental gateway or multi-user components may no longer receive fixes. Upgrade to the latest default-branch version before reporting an issue, where it is safe to do so.

## Reporting a vulnerability

**Please do not disclose security vulnerabilities through public GitHub Issues, Discussions, comments, or pull requests.**

Use GitHub's private vulnerability reporting feature:

1. Open the repository's **Security** tab.
2. Select **Advisories** or **Report a vulnerability**.
3. Submit the report privately to the maintainer.

If GitHub does not show a private reporting option, contact the maintainer through the contact options on the [GitHub profile](https://github.com/subircodz) and ask for a private security-reporting channel. Do not include exploit details or secrets in a public message.

Include, where possible:

- A concise description of the vulnerability and its potential impact.
- Affected commit, version, component, and configuration.
- Reproduction steps and a minimal proof of concept that does not access anyone else's data.
- Any practical mitigation you have identified.

Do not send WhatsApp chat exports, linked-device credentials, QR codes, API keys, session files, databases, or other personal data as part of a report. Redact logs and examples.

## Response and disclosure

The maintainer will make a best effort to acknowledge a report within seven calendar days and to provide updates as the issue is assessed. This is a volunteer-maintained project; a fixed response or remediation time cannot be guaranteed.

Please allow reasonable time for investigation and a fix before public disclosure. We will coordinate a disclosure timeline with the reporter where practical. Reports made in good faith will be handled respectfully.

## Scope and deployment warning

The dashboard and WhatsApp connector are intended to run on the same trusted machine and bind to loopback. Do not expose their ports directly to the internet or an untrusted network. The gateway and multi-user code are experimental and are not a supported public deployment.

The WhatsApp integration uses an unofficial WhatsApp Web-compatible client. This project does not guarantee account safety, uninterrupted operation, or compliance with every third-party service's terms. Users are responsible for securing their own deployments and data.
