def close_user_subject() -> str:
    return "DAOS — Аккаунт закрыт"


def close_user_body() -> str:
    return """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DAOS — Аккаунт закрыт</title>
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
            border-bottom: 2px solid #fef3c7;
            padding-bottom: 20px;
        }
        .header h1 {
            font-size: 26px;
            color: #b45309;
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
        .warning {
            background: #fffbeb;
            border-left: 4px solid #d97706;
            padding: 16px 20px;
            border-radius: 6px;
            margin: 20px 0;
            color: #78350f;
        }
        .warning strong {
            display: block;
            margin-bottom: 8px;
            font-size: 17px;
        }
        .deadline {
            background: #fef3c7;
            border-radius: 8px;
            padding: 12px 16px;
            margin: 16px 0;
            text-align: center;
            font-size: 18px;
            font-weight: 700;
            color: #92400e;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Аккаунт закрыт</h1>
        </div>

        <div class="content">
            <p>Здравствуйте!</p>

            <p>
                Ваш аккаунт в <strong>DAOS</strong> был
                <strong>закрыт</strong>.
            </p>

            <div class="warning">
                <strong>Действие обратимо</strong>
                Вы можете восстановить доступ к аккаунту в течение
                <strong>15 дней</strong> с момента закрытия.
                Все данные сохранятся до истечения этого срока.
            </div>

            <div class="deadline">
                Восстановление доступно 15 дней
            </div>

            <p>
                Чтобы восстановить аккаунт, воспользуйтесь функцией
                восстановления на странице входа или обратитесь в поддержку.
            </p>

            <p>
                По истечении 15 дней аккаунт и все связанные с ним данные
                будут <strong>удалены без возможности восстановления</strong>.
            </p>

            <p>
                Если вы не запрашивали закрытие аккаунта —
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
