"""Source email subjects, text and HTML without additional escaping or URL normalization."""

from knowledge_hub.core.js_values import js_string
from knowledge_hub.integrations.mail.models import Mailer, MailMessage


class EmailService:
    def __init__(self, *, mailer: Mailer, public_url: object) -> None:
        self.mailer, self.public_url = mailer, public_url

    async def send_activation_email(self, email: object, username: object, token: object) -> None:
        link = f"{js_string(self.public_url)}/auth/verify-email?token={js_string(token)}"
        name = js_string(username)
        await self.mailer.send(
            MailMessage(
                to=email,
                subject="激活您的知识库账户",
                text=f"您好 {name}，请点击以下链接激活账户（24 小时内有效）：\n{link}",
                html=(
                    f"\n        <p>您好 <strong>{name}</strong>，</p>"
                    "\n        <p>欢迎注册知识库，请点击下方链接激活账户（24 小时内有效）：</p>"
                    f'\n        <p><a href="{link}">{link}</a></p>'
                    "\n        <p>如非本人操作，请忽略此邮件。</p>\n      "
                ),
            )
        )

    async def send_reset_code_email(self, email: object, username: object, code: object) -> None:
        name, value = js_string(username), js_string(code)
        await self.mailer.send(
            MailMessage(
                to=email,
                subject="密码重置验证码",
                text=f"您好 {name}，您的密码重置验证码是：{value}，10 分钟内有效，请勿泄露。",
                html=(
                    f"\n        <p>您好 <strong>{name}</strong>，</p>"
                    "\n        <p>您正在重置密码，验证码为：</p>"
                    f'\n        <p style="font-size:24px;font-weight:bold;letter-spacing:4px;">{value}</p>'
                    "\n        <p>验证码 10 分钟内有效，请勿泄露给他人。</p>"
                    "\n        <p>如非本人操作，请忽略此邮件。</p>\n      "
                ),
            )
        )
