def restore_user_subject() -> str:
    return "DAOS — Аккаунт восстановлен"


def restore_user_body() -> str:
    return """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DAOS — Аккаунт восстановлен</title>
    <style>
        body {
            font-family: 'Segoe UI', Arial, sans-serif;
            background-color: #f6f9fc;
            margin: 0;
            padding: 0;
        }
        .container {
            max-width: 600px;
            margin: 40px auto;
            background: #ffffff;
            border-radius: 16px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.05);
            padding: 40px 30px;
        }
        .header {
            text-align: center;
            border-bottom: 2px solid #e6f7ec;
            padding-bottom: 20px;
        }
        .header h1 {
            font-size: 26px;
            color: #2f855a;
            margin: 0;
        }
        .content {
            padding: 24px 0;
            color: #2c3e50;
            line-height: 1.7;
            font-size: 16px;
        }
        .footer {
            text-align: center;
            font-size: 13px;
            color: #8899aa;
            border-top: 1px solid #eef2f7;
            padding-top: 20px;
            margin-top: 10px;
        }
        .success {
            background: #f0fff4;
            border-left: 4px solid #38a169;
            padding: 16px 20px;
            border-radius: 6px;
            margin: 20px 0;
            color: #22543d;
        }
        .success strong {
            display: block;
            margin-bottom: 8px;
            font-size: 17px;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Аккаунт восстановлен</h1>
        </div>

        <div class="content">
            <p>Здравствуйте!</p>

            <p>
                Ваш аккаунт в <strong>DAOS</strong> был
                <strong>успешно восстановлен</strong>.
            </p>

            <div class="success">
                <strong>Доступ снова открыт</strong>
                Вы можете войти в систему, используя свой email и пароль.
                Все данные аккаунта сохранены.
            </div>

            <p>
                Если вы не запрашивали восстановление аккаунта —
                <strong>немедленно свяжитесь с поддержкой</strong>.
            </p>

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
