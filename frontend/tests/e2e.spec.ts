import { expect, test } from '@playwright/test';

test.describe('Apollo AgriNexus End-to-End Workflow', () => {
  test('authenticates, configures 7-day job with faulty sensor, runs simulation, verifies 3D Digital Twin, ledgers & benchmarks with zero runtime errors', async ({ page }) => {
    test.setTimeout(240_000);
    const runtimeErrors: string[] = [];
    page.on('pageerror', (err) => runtimeErrors.push(`pageerror: ${err.message}`));
    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        runtimeErrors.push(`console.error: ${msg.text()}`);
      }
    });

    // 1. User authentication (empty ordinary form, mode link switch, visibility toggle, sign in)
    await page.goto('/login');
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();
    await expect(page.getByLabel('Email address', { exact: true })).toHaveValue('');
    await expect(page.getByLabel('Password', { exact: true })).toHaveValue('');

    // Verify registration mode switch & back
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible();
    await expect(page.getByLabel('Name', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible();

    // Fill credentials and verify password visibility control
    await page.getByLabel('Email address', { exact: true }).fill('demo@agrinexus.local');
    const pwInput = page.getByLabel('Password', { exact: true });
    await pwInput.fill('AgriNexus2026!');
    await page.getByRole('button', { name: 'Show password' }).click();
    await expect(pwInput).toHaveAttribute('type', 'text');
    await page.getByRole('button', { name: 'Hide password' }).click();
    await expect(pwInput).toHaveAttribute('type', 'password');

    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page.getByText('Operational Overview')).toBeVisible({ timeout: 15000 });

    // 2. Navigate to job wizard
    await page.getByRole('link', { name: 'New Simulation Job' }).click();
    await expect(page.getByRole('heading', { name: 'Simulation Job Configuration Wizard' })).toBeVisible();

    // 3. Step 1: Sample farm selected -> Next
    await page.getByRole('button', { name: /Next: Configure Sensors/i }).click();

    // 4. Step 2: Configure 1 faulty sensor -> Next
    await page.getByRole('button', { name: '1 Faulty Sensor' }).click();
    await page.getByRole('button', { name: /Next: Simulation Settings/i }).click();

    // 5. Step 3: 7-day duration, 1000 L budget -> Execute Full Simulation
    await page.getByRole('button', { name: /Execute Full Simulation/i }).click();

    // 6. Verify completion, 3D Digital Twin render & results
    await expect(page.getByText('Completed Job Research Report')).toBeVisible({ timeout: 60000 });
    await expect(page.getByText('YES (Verified)')).toBeVisible();
    await expect(page.locator('canvas')).toBeVisible({ timeout: 15000 });

    // 7. Navigate directly to 3D Digital Twin page & switch camera presets + zoom
    await page.getByRole('link', { name: '3D Digital Twin' }).click();
    await expect(page.locator('canvas')).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: 'Zoom in 3D view' }).click();
    await page.getByRole('button', { name: 'Zoom out 3D view' }).click();
    await page.getByRole('button', { name: 'Reset 3D camera' }).click();
    await page.getByRole('button', { name: 'Top-Down' }).click();
    await page.getByRole('button', { name: 'Tank & Pump' }).click();
    await page.getByRole('button', { name: 'Isometric' }).click();

    // 7b. Verify 2D Spatial Editor zoom controls on Farms page
    await page.getByRole('link', { name: 'Farms & 2D Editor' }).click();
    await expect(page.getByRole('button', { name: 'Zoom in 2D canvas' })).toBeVisible();
    await page.getByRole('button', { name: 'Zoom in 2D canvas' }).click();
    await page.getByRole('button', { name: 'Reset 2D zoom' }).click();

    // 7c. Verify User Settings profile update
    await page.getByRole('link', { name: 'Settings' }).click();
    await expect(page.getByRole('button', { name: 'Save Profile' })).toBeVisible();
    await page.getByRole('button', { name: 'Save Profile' }).click();
    await expect(page.getByText('Account profile updated successfully.')).toBeVisible();

    // 7d. Verify Simulation Jobs page has Edit & Delete actions
    await page.getByRole('link', { name: 'Simulation Jobs' }).click();
    await expect(page.getByRole('button', { name: 'Edit' }).first()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Delete' }).first()).toBeVisible();

    // 8. View Water Ledger
    await page.getByRole('link', { name: 'Water Ledger' }).click();
    await expect(page.getByText('VERIFIED')).toBeVisible();

    // 9. View Sensors & Faults and test fault acknowledgement + live duplicate/inject/step
    await page.getByRole('link', { name: 'Sensors & Faults' }).click();
    await expect(page.getByText(/Detected Sensor Fault History/i)).toBeVisible();
    await page.getByRole('button', { name: 'Acknowledged' }).first().click();
    await expect(page.getByText('Fault updated to "Acknowledged".')).toBeVisible();
    await page.getByRole('button', { name: 'Duplicate as Editable Job' }).click();
    await expect(page.getByText(/Created editable Draft copy/i)).toBeVisible();
    await page.getByRole('button', { name: 'Inject Fault' }).click();
    await expect(page.getByText(/Scheduled "spike"/i)).toBeVisible();
    await page.getByRole('button', { name: 'Step +3 Ticks' }).click();
    await expect(page.getByText(/Tick 3\//i)).toBeVisible();

    // 10. Compare algorithms on Benchmarks page
    await page.getByRole('link', { name: 'Benchmarks' }).click();
    await page.getByRole('button', { name: /Run Benchmark Comparison/i }).click();
    await expect(page.getByText('Comparative Results:')).toBeVisible({ timeout: 150000 });

    expect(runtimeErrors).toEqual([]);
  });
});
