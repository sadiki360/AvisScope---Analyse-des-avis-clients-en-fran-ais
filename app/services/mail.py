import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from os import environ
from urllib.parse import urlsplit

from app.services.security import development_mode


@dataclass(frozen=True)
class InvitationMailer:
    base_url: str
    host: str
    port: int
    sender: str
    username: str
    password: str
    implicit_tls: bool

    @classmethod
    def from_environment(cls) -> "InvitationMailer":
        host = environ.get("SMTP_HOST", "")
        sender = environ.get("SMTP_FROM", "")
        base = environ.get("PUBLIC_BASE_URL", "")
        if development_mode():
            base = base or "http://127.0.0.1:8000"
        url = urlsplit(base)
        if (
            not url.hostname or url.username is not None or url.path not in {"", "/"}
            or url.query or url.fragment
            or url.scheme not in ({"https", "http"} if development_mode() else {"https"})
        ):
            raise ValueError("PUBLIC_BASE_URL doit être une origine HTTPS valide en production.")
        if not host and not development_mode():
            raise ValueError("Configurez SMTP_HOST pour inviter des collègues en production.")
        if host and not sender:
            raise ValueError("Définissez SMTP_FROM pour les invitations.")
        implicit_tls = environ.get("SMTP_IMPLICIT_TLS") == "1"
        port = int(environ.get("SMTP_PORT", "") or (465 if implicit_tls else 587))
        if not 1 <= port <= 65535:
            raise ValueError("Le port SMTP est invalide.")
        return cls(
            base.rstrip("/"), host, port, sender,
            environ.get("SMTP_USERNAME", ""), environ.get("SMTP_PASSWORD", ""), implicit_tls,
        )

    def deliver(self, recipient: str, token: str) -> str | None:
        """Renvoie le lien en mode local sans SMTP, après envoi renvoie None."""
        link = f"{self.base_url}/invitations/accept#token={token}"
        if not self.host:
            return link
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = "Invitation à rejoindre AvisScope"
        message.set_content(
            "Vous avez été invité à rejoindre une organisation AvisScope.\n"
            "Connectez-vous avec cette adresse e-mail, puis ouvrez le lien suivant. "
            "Il expire dans 48 heures et ne peut être utilisé qu’une fois.\n\n" + link
        )
        context = ssl.create_default_context()
        if self.implicit_tls:
            connection = smtplib.SMTP_SSL(self.host, self.port, timeout=10, context=context)
        else:
            connection = smtplib.SMTP(self.host, self.port, timeout=10)
        with connection as smtp:
            if not self.implicit_tls:
                smtp.starttls(context=context)
            if self.username:
                smtp.login(self.username, self.password)
            smtp.send_message(message)
        return None
