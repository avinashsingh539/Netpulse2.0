import { test, expect } from '@playwright/test';

test.describe('NetPulse Dashboard Smoke Tests', () => {
  test('application startup and navigation', async ({ page }) => {
    await page.goto('/');
    
    // Verify the app loads
    await expect(page).toHaveTitle(/netpulse/i);
    
    // Navigate to devices
    await page.click('text=Devices');
    await expect(page.locator('text=Devices')).toBeVisible();
    
    // Navigate to live monitoring
    await page.click('text=Live Monitoring');
    await expect(page.locator('text=Live Monitoring')).toBeVisible();
    
    // Navigate to network health
    await page.click('text=Network Health');
    await expect(page.locator('text=Network Health')).toBeVisible();
    
    // Navigate to alerts
    await page.click('text=Alerts');
    await expect(page.locator('text=Alerts')).toBeVisible();
  });

  test('theme switching', async ({ page }) => {
    await page.goto('/');
    
    // Click theme toggle button
    const themeToggle = page.locator('[data-testid="theme-toggle"]');
    if (await themeToggle.isVisible()) {
      await themeToggle.click();
      await page.waitForTimeout(500);
      // Theme should have switched
    }
  });

  test('sidebar collapse', async ({ page }) => {
    await page.goto('/');
    
    const sidebar = page.locator('nav, aside, [data-testid="sidebar"]');
    if (await sidebar.isVisible()) {
      const toggleButton = page.locator('[data-testid="sidebar-toggle"], button[aria-label*="sidebar"], button[aria-label*="menu"]');
      if (await toggleButton.isVisible()) {
        await toggleButton.click();
        await page.waitForTimeout(500);
      }
    }
  });
});

test.describe('Responsive Layout Tests', () => {
  test('renders at 1920x1080', async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.goto('/');
    await expect(page.locator('body')).toBeVisible();
    await page.screenshot({ path: 'e2e/screenshots/1920x1080.png', fullPage: true });
  });

  test('renders at 1366x768', async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto('/');
    await expect(page.locator('body')).toBeVisible();
    await page.screenshot({ path: 'e2e/screenshots/1366x768.png', fullPage: true });
  });
});

test.describe('Dark and Light Theme Screenshots', () => {
  test('dark theme at 1920x1080', async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.goto('/');
    await page.waitForTimeout(1000);
    await page.screenshot({ path: 'e2e/screenshots/dark-1920x1080.png', fullPage: true });
  });

  test('light theme at 1920x1080', async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.goto('/');
    const themeToggle = page.locator('[data-testid="theme-toggle"]');
    if (await themeToggle.isVisible()) {
      await themeToggle.click();
      await page.waitForTimeout(500);
    }
    await page.screenshot({ path: 'e2e/screenshots/light-1920x1080.png', fullPage: true });
  });

  test('chart showcase at 1920x1080', async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.goto('/live');
    await page.waitForTimeout(2000);
    await page.screenshot({ path: 'e2e/screenshots/chart-showcase-1920x1080.png', fullPage: true });
  });
});