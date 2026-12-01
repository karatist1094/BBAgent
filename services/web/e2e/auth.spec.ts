import { expect, test } from '@playwright/test';

test('shows only sign-in until the session is established', async ({ page }) => {
  const session = { csrf: 'test-csrf', demo: false, can_sign: true, balance: null };
  let releaseSessionCheck!: () => void;
  const sessionCheck = new Promise<void>(resolve => { releaseSessionCheck = resolve; });
  let releaseLogin!: () => void;
  const successfulLogin = new Promise<void>(resolve => { releaseLogin = resolve; });

  await page.route('**/session', async route => {
    await sessionCheck;
    await route.fulfill({ status: 401, json: { detail: 'Требуется вход.' } });
  });
  await page.route('**/auth/login', async route => {
    if (route.request().postDataJSON().password === 'wrong-test-password') {
      await route.fulfill({ status: 401, json: { detail: 'Неверный логин или пароль.' } });
      return;
    }
    await successfulLogin;
    await route.fulfill({ json: session });
  });
  await page.route('**/runs', route => route.fulfill({ json: [] }));

  await page.goto('/');
  const message = page.getByRole('textbox', { name: 'Сообщение' });
  const quickRequests = page.getByRole('complementary', { name: 'Быстрые запросы' });
  await expect(page.getByRole('status')).toHaveText('Проверяем сессию…');
  await expect(message).toHaveCount(0);
  await expect(quickRequests).toHaveCount(0);

  releaseSessionCheck();
  const login = page.getByRole('form', { name: 'Вход в бизнес-банк' });
  const password = login.getByLabel('Пароль');
  await expect(login).toBeVisible();
  await expect(message).toHaveCount(0);
  await expect(quickRequests).toHaveCount(0);

  await password.fill('wrong-test-password');
  await login.getByRole('button', { name: 'Войти' }).click();
  await expect(login.getByRole('alert')).toHaveText('Неверный логин или пароль.');
  await expect(message).toHaveCount(0);

  await password.fill('correct-test-password');
  await login.getByRole('button', { name: 'Войти' }).click();
  await expect(login.getByRole('button', { name: 'Входим…' })).toBeDisabled();
  await expect(message).toHaveCount(0);
  await expect(quickRequests).toHaveCount(0);

  releaseLogin();
  await expect(login).toHaveCount(0);
  await expect(message).toBeEditable();
  await expect(quickRequests).toBeVisible();
});
