from app.common.enums.roles import RolesEnum


def assign_role_subject(role: RolesEnum) -> str:
    return f"DAOS — Вам назначена роль {role}"


def assign_role_body(role: RolesEnum) -> str:
    return f"""
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DAOS — Роль назначена</title>
    <style>
        body {{
            font-family: 'Segoe UI', Arial, sans-serif;
            background-color: #f6f9fc;
            margin: 0;
            padding: 0;
        }}
        .container {{
            max-width: 600px;
            margin: 40px auto;
            background: #ffffff;
            border-radius: 16px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.05);
            padding: 40px 30px;
        }}
        .header {{
            text-align: center;
            border-bottom: 2px solid #e8f0f8;
            padding-bottom: 20px;
        }}
        .header h1 {{
            font-size: 26px;
            color: #1a2b3c;
            margin: 0;
        }}
        .content {{
            padding: 24px 0;
            color: #2c3e50;
            line-height: 1.7;
            font-size: 16px;
        }}
        .footer {{
            text-align: center;
            font-size: 13px;
            color: #8899aa;
            border-top: 1px solid #eef2f7;
            padding-top: 20px;
            margin-top: 10px;
        }}
        .role-badge {{
            display: inline-block;
            background: #2a7de1;
            color: #ffffff;
            padding: 6px 16px;
            border-radius: 8px;
            font-weight: 600;
            font-size: 15px;
            margin: 4px 0;
        }}
        .warning {{
            background: #fff5f5;
            border-left: 4px solid #e53e3e;
            padding: 16px 20px;
            border-radius: 6px;
            margin: 20px 0;
            color: #742a2a;
        }}
        .warning strong {{
            display: block;
            margin-bottom: 8px;
            font-size: 17px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Роль назначена</h1>
        </div>

        <div class="content">
            <p>Здравствуйте!</p>

            <p>
                Вам была назначена новая роль в <strong>DAOS</strong>:
            </p>

            <p>
                <span class="role-badge">{role}</span>
            </p>

            <p>
                Новые возможности станут доступны после следующего входа в систему.
                Если вы уже авторизованы — перезайдите, чтобы обновить права доступа.
            </p>

            <div class="warning">
                <strong>Если это не вы</strong>
                Если вы не запрашивали изменение роли —
                <strong>немедленно свяжитесь с поддержкой</strong>.
            </div>

            <p>С уважением,<br><strong>Команда DAOS</strong></p>
        </div>

        <div class="footer">
            <p>Это письмо было отправлено автоматически.<br>Пожалуйста, не отвечайте на него.</p>
            <p>©DAOS</p>
        </div>
    </div>
</body>
</html>
"""
