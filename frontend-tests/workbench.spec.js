const { test, expect, devices } = require('@playwright/test');

const url = process.env.FG_TEST_URL || 'http://127.0.0.1:8084';

test('overview renders the benchmark and service status', async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 920 });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(url);
  await expect(page.getByRole('heading', { name: 'Resumen de riesgo' })).toBeVisible();
  await expect(page.getByText('Servicio activo')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Comparación de modelos' })).toBeVisible();
  await expect(page.locator('#metric-ap')).toHaveText(/0[,.]798/);
  await expect(page.getByRole('cell', { name: 'XGBoost · Seleccionado' })).toBeVisible();
  expect(errors).toEqual([]);
  if (process.env.FG_SCREENSHOT) await page.screenshot({ path: process.env.FG_SCREENSHOT, fullPage: true });
});

test('a prototype can be scored and its alert closed', async ({ page }) => {
  await page.goto(url);
  await page.getByRole('link', { name: 'Evaluar', exact: true }).click();
  await page.getByRole('button', { name: /Prototipo habitual/ }).click();
  await expect(page.getByText('Sin alerta', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: /Prototipo de la clase positiva/ }).click();
  await expect(page.getByText('Enviar a revisión', { exact: true })).toBeVisible();
  const identifier = (await page.locator('#result').getByText(/Evaluación /).textContent()).split(' ')[1];
  await page.getByRole('link', { name: /Abrir cola de revisión/ }).click();
  const row = page.getByRole('row').filter({ hasText: identifier });
  await row.getByRole('button', { name: 'Revisar' }).click();
  await page.getByLabel('Resultado').selectOption('legitimate');
  await page.getByLabel('Nota de revisión').fill('Revisión de la prueba de navegador.');
  await page.getByRole('button', { name: 'Cerrar caso' }).click();
  await expect(page.getByRole('status')).toHaveText('Revisión registrada.');
  await expect(row).toHaveCount(0);
  await page.getByLabel('Estado').selectOption('legitimate');
  await expect(row.getByText('Legítima', { exact: true })).toBeVisible();
});

test.describe('on mobile', () => {
  const { defaultBrowserType, ...mobile } = devices['Pixel 7'];
  test.use(mobile);

  test('overview and controls fit the viewport', async ({ page }) => {
    await page.goto(url);
    await expect(page.getByRole('heading', { name: 'Resumen de riesgo' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(412);
    await page.getByRole('link', { name: 'Evaluar', exact: true }).click();
    await page.getByLabel('Características en JSON').fill('{');
    await page.getByRole('button', { name: 'Calcular puntuación' }).click();
    await expect(page.getByText('El texto ingresado no es JSON válido.')).toBeVisible();
  });
});
