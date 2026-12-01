def delete_user_subject() -> str:
    return "DAOS — Аккаунт удалён"


def delete_user_body() -> str:
    return """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DAOS — Аккаунт удалён</title>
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
            border-bottom: 2px solid #fde8e8;
            padding-bottom: 20px;
        }
        .header h1 {
            font-size: 26px;
            color: #c53030;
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
            background: #fff5f5;
            border-left: 4px solid #e53e3e;
            padding: 16px 20px;
            border-radius: 6px;
            margin: 20px 0;
            color: #742a2a;
        }
        .warning strong {
            display: block;
            margin-bottom: 8px;
            font-size: 17px;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>Аккаунт удалён</h1>
        </div>

        <div class="content">
            <p>Здравствуйте!</p>

            <p>
                Ваш аккаунт в <strong>DAOS</strong> был
                <strong>безвозвратно удалён</strong>.
            </p>

            <div class="warning">
                <strong>Восстановление невозможно</strong>
                Все данные, связанные с аккаунтом, удалены без возможности
                восстановления. Повторная регистрация потребуется с нуля.
            </div>

            <p>
                Если вы не запрашивали удаление аккаунта —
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
