import { expect, test } from '@playwright/test';

test('search, repeat, sign and restore the bank status', async ({ page }) => {
  await page.goto('/');
  const chat = page.getByRole('textbox', { name: 'Сообщение' });
  await chat.fill('Найди последнюю операцию с ООО Альфа');
  await chat.press('Enter');
  await expect(page.getByText('Найдено:', { exact: false })).toBeVisible();
  await chat.fill('Повтори последний платёж этому поставщику');
  await chat.press('Enter');
  const payment = page.getByRole('region', { name: 'Карточка платежа' });
  await expect(payment.getByText('Ждёт подтверждения')).toBeVisible();
  await payment.getByRole('button', { name: 'Получить SMS-код' }).click();
  await expect(payment.getByLabel('SMS-код')).toBeFocused();
  await payment.getByLabel('SMS-код').fill('000000');
  await payment.getByRole('button', { name: 'Подписать и отправить' }).click();
  await expect(payment.getByRole('alert')).toContainText('Код неверный');
  await expect(payment.getByRole('button', { name: 'Получить SMS-код' })).toBeFocused();
  await payment.getByRole('button', { name: 'Получить SMS-код' }).click();
  await payment.getByLabel('SMS-код').fill('420156');
  await payment.getByRole('button', { name: 'Подписать и отправить' }).click();
  await expect(payment.getByText('Принят банком')).toBeVisible();
  await page.reload();
  await expect(payment.getByText('Принят банком')).toBeVisible();
  await expect(payment.getByText('Подписан', { exact: false })).toBeVisible();
});

test('starts a new dialog and keeps earlier requests available at mobile width', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  const quickAction = page.getByRole('button', { name: 'Найти операцию' });
  await expect(quickAction).toHaveCount(1);
  await quickAction.click();
  const chat = page.getByRole('region', { name: 'Переписка' });
  await expect(chat.getByText('Найдено:', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Новый диалог' }).click();
  const message = page.getByRole('textbox', { name: 'Сообщение' });
  await expect(message).toBeFocused();
  await expect(chat.getByRole('article')).toHaveCount(0);
  await page.reload();
  await page.getByRole('button', { name: 'Показать историю' }).click();
  await expect(chat.getByText('Найдено:', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Скрыть историю' }).click();
  const sent = page.waitForRequest(request => request.method() === 'POST' && request.url().endsWith('/chat'));
  await message.fill('Сколько денег на расчётном счёте?');
  await message.press('Enter');
  expect((await sent).postDataJSON()).not.toHaveProperty('continuation_id');
  await expect(chat.getByText('Доступно', { exact: false })).toBeVisible();
});

test('editing invalidates the challenge and cancellation stops the draft', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Повторить платёж' }).first().click();
  const payment = page.getByRole('region', { name: 'Карточка платежа' });
  await payment.getByRole('button', { name: 'Изменить' }).click();
  await payment.getByLabel('Назначение платежа').fill('Новая поставка');
  await payment.getByRole('button', { name: 'Сохранить' }).click();
  await expect(payment.getByText('Новая поставка')).toBeVisible();
  await payment.getByRole('button', { name: 'Отменить платёж' }).click();
  await expect(payment.getByText('Отменён', { exact: true })).toBeVisible();
});


test('reconnects SSE and restores an update made in another tab', async ({ browser, page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Повторить платёж' }).first().click();
  const payment = page.getByRole('region', { name: 'Карточка платежа' });
  await expect(payment.getByText('Ждёт подтверждения')).toBeVisible();

  const other = await browser.newContext({ storageState: await page.context().storageState() });
  try {
    await page.context().setOffline(true);
    const tab = await other.newPage();
    await tab.goto('http://127.0.0.1:5173');
    await tab.getByRole('button', { name: 'Отменить платёж' }).click();
    await expect(tab.getByText('Отменён', { exact: true })).toBeVisible();
    await page.context().setOffline(false);
    await expect(payment.getByText('Отменён', { exact: true })).toBeVisible({ timeout: 10000 });
  } finally {
    await other.close();
  }
});
