import { chromium, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
const { password, url } = JSON.parse(readFileSync(0, 'utf8'))
const out = process.argv[2]
const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || undefined })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 950 }, locale: 'zh-CN' })
  const shot = async (name) => page.screenshot({ path: resolve(out, name + '.png'), animations: 'disabled' })
  const button = (name) => page.getByRole('button', { name, exact: true }).first()
  await page.goto(url)
  await page.getByLabel('维护账号').fill('review_a')
  await page.locator('input[type=password]').fill(password)
  await button('登录').click()
  const row = page.locator('tbody tr').filter({ hasText: '宫保鸡丁' }).first()
  await expect(row).toContainText('13.50', { timeout: 12000 })
  await shot('dashboard')
  await row.getByText('审核').click()
  const drawer = page.locator('.el-drawer:visible')
  await expect(drawer).toBeInViewport({ ratio: 0.95 })
  await expect(drawer).toContainText('午餐窗口公示价')
  await drawer.getByPlaceholder('填写可核对的事实，不含个人信息').fill('窗口确认')
  await shot('price')
  await button('审核通过').click()
  await button('确认操作').click()
  await expect(drawer).toHaveCount(0)
  await expect(row).toHaveCount(0)
  await page.locator('nav').getByTitle('窗口热度').click()
  await expect(page.locator('tbody')).toBeVisible()
  const places = page.getByLabel('食堂', { exact: true })
  await places.selectOption({
    label: (await places.locator('option').allTextContents()).find((x) => x.includes('南区二楼')),
  })
  await expect(page.locator('tbody td:nth-child(2)').filter({ hasText: /^\d+$/ }).first()).toBeVisible()
  await shot('activity')
  await page.locator('nav').getByTitle('菜品管理').click()
  await expect(page.locator('tbody img').first()).toBeVisible()
  await expect
    .poll(() =>
      page.locator('tbody img').evaluateAll((els) => els.filter((el) => el.naturalWidth > 0).length),
    )
    .toBeGreaterThan(1)
  await shot('catalog')
} finally {
  await browser.close()
}
