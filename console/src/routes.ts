// The browser and the loopback development proxy use the same restricted
// routes. No prefix, origin or forwarding target is taken from user input.
const uuid = '[a-f0-9-]{36}'
const opaque = '[A-Za-z0-9_-]{1,128}'
const admin = [
  'session',
  'summary',
  'changes(?:/' + uuid + ')?',
  'users(?:/' + opaque + '/access)?',
  'venues',
  'venue-changes(?:/preview|/' + uuid + '/review)?',
  'media(?:/' + uuid + '/actions)?',
  'review-reports',
  'config(?:/preview|/drafts(?:/' + uuid + '(?:/(?:withdraw|review))?)?|/history)?',
  'audit(?:/' + uuid + '/revert)?',
].join('|')
const jsonRoutes = [
  '/v1/(?:login|logout|catalog|menus|changes(?:/' + uuid + '/review)?)',
  '/v2/admin/(?:' + admin + ')',
  '/v2/reviews/(?:queue|' + uuid + '/decide)',
  '/v2/media-changes(?:/' + uuid + '(?:/withdraw)?)?',
  '/v2/bootstrap',
].join('|')
const imageRoute = '/v2/media/' + opaque + '/[0-9]+/[a-f0-9]{64}'

export const allowedJson = new RegExp('^(?:' + jsonRoutes + ')(?:[?]|$)')
export const allowedImage = new RegExp('^' + imageRoute + '$')
export const labProxy = '^/_lab(?:' + jsonRoutes + '|' + imageRoute + ')(?:[?]|$)'
