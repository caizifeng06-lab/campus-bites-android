import { test, expect } from 'vitest'
import { amount, decision, clone, reviewable, safeLink } from '../src/domain'
import { createDemo, makeUsers, simulateReview } from '../src/demo'
const [reviewer, other, admin, student] = makeUsers()
test('integer yuan, cents and unknown prices', () => {
  expect(['0', '0.11', '999.99', '', '-1', '1e2', '0.011', '1000'].map(amount)).toEqual([
    0,
    0.11,
    999.99,
    null,
    null,
    null,
    null,
    null,
  ])
})
test('authorization defaults to deny and self review fails', () => {
  const x = createDemo('丽湖', '午餐').changes[0]
  expect([reviewer, other, admin, student].map((a) => reviewable(a, x))).toEqual([true, false, false, false])
  expect(reviewable(reviewer, { ...x, mine: true })).toBe(false)
  expect(reviewable(reviewer, { ...x, canReview: undefined })).toBe(false)
})
test('adoption preserves the stable ID and submitted evidence', () => {
  const s = createDemo('粤海', '午餐')
  const x = s.changes[0],
    before = clone(s.offers[0])
  simulateReview(s, reviewer, x.id, true, '价签')
  expect(s.offers[0]).toMatchObject({ id: before.id, price: 14, revision: 129, media: before.media })
  expect(x.old).toEqual(before)
  expect(() => simulateReview(s, reviewer, x.id, true, '第二次')).toThrow()
})
test('stale or rejected requests do not publish', () => {
  for (const stale of [false, true]) {
    const s = createDemo('粤海', '午餐'),
      x = s.changes[0]
    if (stale) s.offers[0].revision++
    simulateReview(s, reviewer, x.id, stale, '已复核')
    expect(x.result).toBe(stale ? '版本冲突' : '已驳回')
    if (stale) expect(() => decision(x)).toThrow('版本冲突')
    expect(s.boot.catalog_version).toBe(128)
    expect(s.offers[0].price).toBe(12)
  }
})
test('media attribution only links to HTTPS', () => {
  expect(safeLink('javascript:alert(1)')).toBeUndefined()
  expect(safeLink('https://example.org/')).toBe('https://example.org/')
})
