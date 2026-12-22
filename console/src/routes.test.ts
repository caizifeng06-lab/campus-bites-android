import { expect, test } from 'vitest'
import { allowedImage, allowedJson, labProxy } from './routes'

const id = '00000000-0000-4000-8000-000000000010'
const image = '/v2/media/resource-6/3/' + 'a'.repeat(64)
const proxy = new RegExp(labProxy)

test('审批、反向申请及媒体详情同时在服务端口与本机代理白名单内', () => {
  const adminPaths = [
    'session',
    'summary',
    'users',
    'users/abc/access',
    'audit',
    'audit/' + id + '/revert',
    'media',
    'media/' + id + '/actions',
    'review-reports',
    'venues',
    'venue-changes',
    'venue-changes/preview',
    'venue-changes/' + id + '/review',
    'changes',
    'changes/' + id,
    'config',
    'config/history',
    'config/preview',
    'config/drafts',
    'config/drafts/' + id,
    'config/drafts/' + id + '/review',
    'config/drafts/' + id + '/withdraw',
  ]
  const paths = [
    '/v1/catalog',
    '/v1/menus',
    '/v1/login',
    '/v1/logout',
    '/v1/changes',
    '/v1/changes/' + id + '/review',
    '/v2/bootstrap',
    '/v2/media-changes',
    '/v2/media-changes/' + id,
    '/v2/media-changes/' + id + '/withdraw',
    '/v2/reviews/queue',
    '/v2/reviews/' + id + '/decide',
    ...adminPaths.map((path) => '/v2/admin/' + path),
  ]
  for (const path of paths) {
    expect(path).toMatch(allowedJson)
    expect(path + '?campus=scope').toMatch(allowedJson)
    expect('/_lab' + path).toMatch(proxy)
    expect(path).not.toMatch(allowedImage)
  }
})

test('图片绑定只认版本和摘要完整的本地媒体路径', () => {
  expect(image).toMatch(allowedImage)
  expect('/_lab' + image).toMatch(proxy)
  expect(image).not.toMatch(allowedJson)
  expect(image + '?url=other').not.toMatch(allowedImage)
})

test('不转发外部地址、个人数据或白名单以外的请求', () => {
  for (const path of [
    'https://invalid.invalid/',
    '//other',
    '/v1/register',
    '/v1/data/a',
    '/v1/changes/' + id,
    '/v2/me/meals',
    '/v2/admin/users/../access',
    image + '/other',
    '/v2/admin/secret',
    '/v2/reviews/another/path',
  ]) {
    expect(path).not.toMatch(allowedJson)
    expect(path).not.toMatch(allowedImage)
    expect('/_lab' + path).not.toMatch(proxy)
  }
})
