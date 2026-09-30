"""The mail providers an administrator can pick instead of typing SMTP details.

Choosing "Gmail" should be the whole job. Nobody setting up a hiring drive wants
to look up whether Google is 465 or 587, or which of those two means STARTTLS —
and getting it wrong produces a timeout twenty seconds later with no clue in it.

These are presets, not OAuth. A real "Sign in with Google" button needs each
installation to register its own OAuth client, get it verified for a restricted
scope, and keep a client secret — which is a week of Google's paperwork before
anyone can send one email, and impossible to ship in a public repository because
the secret cannot be in it. An app password is one page, works the same for
self-hosters, and is what every provider here documents for SMTP. So: pick the
provider, paste one password, send a test.

Everything below is public documentation, not configuration. It is served to the
browser so the form can tell somebody exactly what to paste, and nothing here is
secret.
"""

from __future__ import annotations

PROVIDERS: list[dict] = [
    {
        "id": "gmail",
        "name": "Gmail",
        "blurb": "A personal @gmail.com mailbox, or Google Workspace.",
        "host": "smtp.gmail.com",
        "port": 587,
        "security": "starttls",
        "username_label": "Gmail address",
        "username_hint": "The full address, including @gmail.com or your Workspace domain.",
        "password_label": "App password",
        "password_hint": "16 characters from Google. Your normal password will not work.",
        "sender_is_login": True,
        "steps": [
            "Turn on 2-Step Verification on the Google account — app passwords do "
            "not exist without it.",
            "Open Google's app passwords page and create one named, say, "
            "\"Assessments\".",
            "Paste the 16 characters here. Spaces in it do not matter.",
        ],
        "link": {"label": "Create an app password",
                 "url": "https://myaccount.google.com/apppasswords"},
        "note": "Gmail sends about 500 messages a day, Workspace about 2,000. "
                "Fine for a hiring drive, not for a mailing list.",
    },
    {
        "id": "microsoft",
        "name": "Microsoft 365 / Outlook",
        "blurb": "An Outlook.com mailbox or a Microsoft 365 work account.",
        "host": "smtp.office365.com",
        "port": 587,
        "security": "starttls",
        "username_label": "Work or school address",
        "username_hint": "The full address you sign in with.",
        "password_label": "App password",
        "password_hint": "Created under Security info, once 2-step verification is on.",
        "sender_is_login": True,
        "steps": [
            "Turn on two-step verification for the account.",
            "Under Security info, add an app password and copy it.",
            "If your tenant has SMTP AUTH switched off, an administrator has to "
            "enable it for this mailbox first — Microsoft disables it by default "
            "on new tenants.",
        ],
        "link": {"label": "Microsoft's SMTP AUTH notes",
                 "url": "https://aka.ms/smtp_auth_disabled"},
        "note": "The commonest failure here is not the password: it is SMTP AUTH "
                "being disabled tenant-wide.",
    },
    {
        "id": "zoho",
        "name": "Zoho Mail",
        "blurb": "Zoho's free custom-domain mail.",
        "host": "smtp.zoho.com",
        "port": 587,
        "security": "starttls",
        "username_label": "Zoho address",
        "username_hint": "The full mailbox address.",
        "password_label": "App password",
        "password_hint": "From Zoho Accounts → Security → App passwords.",
        "sender_is_login": True,
        "host_editable": True,
        "steps": [
            "Create an app password in Zoho Accounts → Security.",
            "If your account is on Zoho's Indian or European data centre, change "
            "the server to smtp.zoho.in or smtp.zoho.eu — the .com server will "
            "reject your login otherwise.",
        ],
        "link": {"label": "Zoho app passwords",
                 "url": "https://accounts.zoho.com/home#security/app_password"},
    },
    {
        "id": "resend",
        "name": "Resend",
        "blurb": "A sending service with a free tier. Good when mail must not "
                 "land in spam.",
        "host": "smtp.resend.com",
        "port": 587,
        "security": "starttls",
        "username_label": "Username",
        "username_fixed": "resend",
        "username_hint": "Always the word resend.",
        "password_label": "API key",
        "password_hint": "The key beginning re_ from the Resend dashboard.",
        "steps": [
            "Add and verify your domain in Resend (a few DNS records).",
            "Create an API key and paste it as the password.",
            "The from address has to be on the domain you verified.",
        ],
        "link": {"label": "Resend SMTP", "url": "https://resend.com/docs/send-with-smtp"},
        "note": "3,000 messages a month free, and it handles SPF and DKIM for you.",
    },
    {
        "id": "brevo",
        "name": "Brevo",
        "blurb": "300 messages a day free, no card.",
        "host": "smtp-relay.brevo.com",
        "port": 587,
        "security": "starttls",
        "username_label": "Login",
        "username_hint": "The login Brevo shows on its SMTP page — not always "
                         "your account email.",
        "password_label": "SMTP key",
        "password_hint": "Generated on Brevo's SMTP & API page.",
        "steps": [
            "Open Brevo → SMTP & API → SMTP.",
            "Copy the login it shows and generate an SMTP key.",
            "Verify the sender address you want to send from.",
        ],
        "link": {"label": "Brevo SMTP settings", "url": "https://app.brevo.com/settings/keys/smtp"},
    },
    {
        "id": "sendgrid",
        "name": "SendGrid",
        "blurb": "Twilio SendGrid.",
        "host": "smtp.sendgrid.net",
        "port": 587,
        "security": "starttls",
        "username_label": "Username",
        "username_fixed": "apikey",
        "username_hint": "Literally the word apikey — not your account name.",
        "password_label": "API key",
        "password_hint": "The key beginning SG. — it is shown once.",
        "steps": [
            "Create an API key with Mail Send permission.",
            "Verify a single sender, or authenticate your domain.",
            "Username stays apikey; the key itself is the password.",
        ],
        "link": {"label": "SendGrid SMTP", "url": "https://www.twilio.com/docs/sendgrid/for-developers/sending-email/integrating-with-the-smtp-api"},
    },
    {
        "id": "mailgun",
        "name": "Mailgun",
        "host": "smtp.mailgun.org",
        "port": 587,
        "security": "starttls",
        "blurb": "Mailgun's SMTP relay.",
        "username_label": "SMTP login",
        "username_hint": "postmaster@your-domain, from the domain's settings page.",
        "password_label": "SMTP password",
        "password_hint": "Shown next to the login; it can be reset there.",
        "steps": [
            "Open your sending domain in Mailgun and find SMTP credentials.",
            "Use the postmaster login and its password.",
            "EU domains use smtp.eu.mailgun.org instead.",
        ],
        "host_editable": True,
        "link": {"label": "Mailgun SMTP credentials", "url": "https://app.mailgun.com/"},
    },
    {
        "id": "ses",
        "name": "Amazon SES",
        "blurb": "Cheapest at volume, most setup.",
        "host": "email-smtp.ap-south-1.amazonaws.com",
        "port": 587,
        "security": "starttls",
        "host_editable": True,
        "username_label": "SMTP username",
        "username_hint": "The generated username — not your AWS access key id.",
        "password_label": "SMTP password",
        "password_hint": "The generated SMTP password, shown once when you create "
                         "the credentials.",
        "steps": [
            "In SES, create SMTP credentials; AWS gives you a username and "
            "password that are not your IAM keys.",
            "Change the region in the server address to the one you created them "
            "in — credentials are per region.",
            "A new account is in the sandbox: it can only send to addresses you "
            "have verified, until you ask AWS for production access.",
        ],
        "link": {"label": "SES SMTP credentials",
                 "url": "https://docs.aws.amazon.com/ses/latest/dg/smtp-credentials.html"},
    },
    {
        "id": "custom",
        "name": "Other SMTP server",
        "blurb": "Your own server, or a provider not listed here.",
        "host": "",
        "port": 587,
        "security": "starttls",
        "host_editable": True,
        "username_label": "Username",
        "username_hint": "Usually the full mailbox address. Leave blank if the "
                         "server does not ask for a login.",
        "password_label": "Password",
        "password_hint": "",
        "steps": [
            "STARTTLS on 587 is what most servers want.",
            "SSL/TLS on 465 is the older always-encrypted port.",
            "No encryption is only safe for a mail server on this machine.",
        ],
    },
]

BY_ID = {p["id"]: p for p in PROVIDERS}
DEFAULT = "custom"


def get(provider_id: str | None) -> dict:
    """The preset for an id, falling back to the custom one."""
    return BY_ID.get((provider_id or "").strip().lower(), BY_ID[DEFAULT])


def known(provider_id: str | None) -> bool:
    return (provider_id or "").strip().lower() in BY_ID
