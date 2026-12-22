import type { Account, Boot, Change, Offer } from './domain'
import { allowedImage, allowedJson } from './routes'

const prefix = __CONNECTED__ ? '/console-api' : '/_lab'

export function mediaUrl(path?: string) {
  return path && allowedImage.test(path) ? prefix + path : undefined
}

function bindMedia(o: Offer) {
  if (!o.media) return
  const url = mediaUrl(o.media.url)
  o.media = url ? { ...o.media, url } : null
}

export class HttpError extends Error {
  constructor(
    public status: number,
    public code: string,
  ) {
    super(
      (
        {
          400: '请检查字段和证据格式',
          401: '账号、口令无效或会话已过期',
          403: '无此权限，或申请由本人提交',
          404: '资源已失效',
          409: '版本冲突或已处理，请刷新复核',
          429: '操作过快，请稍后重试',
          422: '配置内容不符合校区规则，请核对取值和生效时间',
          503: '服务繁忙，请稍后刷新',
        } as Record<number, string>
      )[status] || '服务连接失败，写入结果请重读核对',
    )
  }
}
export interface Summary {
  total: number
  verified: number
  missingImages: number
  pending: number
  asOf: number
  heat: {
    placeId: string
    place: string
    threshold: number
    places: { placeId: string; place: string }[]
    items: { windowId: string; stall: string; views24h: number | null; consentedToday: number | null }[]
  }
}
export interface Batch<T> {
  items: T[]
  total: number
  nextCursor: string | null
  next?: string
}
interface Session {
  permissions: string[]
  uid: string
  role: string
  scopes: string[]
  authRevision: number
}
type Login = Account & { token: string; expires: number }
export class ServiceApi {
  private token = ''
  private async request<T>(path: string, body?: unknown, auth = true): Promise<T> {
    if (!allowedJson.test(path)) throw new HttpError(400, 'invalid_path')
    const headers: Record<string, string> = {}
    if (auth && this.token) headers.Authorization = 'Bearer ' + this.token
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    let res: Response
    try {
      res = await fetch(prefix + path, {
        mode: 'same-origin',
        method: body === undefined ? 'GET' : 'POST',
        body: JSON.stringify(body),
        cache: 'no-store',
        redirect: 'error',
        credentials: 'omit',
        headers,
        signal: AbortSignal.timeout(9000),
      })
    } catch {
      throw new HttpError(0, 'unknown')
    }
    const value = await res.json().catch(() => null)
    if (!res.ok || !value) throw new HttpError(res.status, value?.error || 'malformed')
    return value
  }
  admin<T>(path: string, params: Record<string, string> = {}, body?: unknown) {
    const q = new URLSearchParams(params).toString()
    return this.request<T>(
      '/v2/' +
        (path.startsWith('reviews/') || path.startsWith('media-changes') ? '' : 'admin/') +
        path +
        (q ? '?' + q : ''),
      body,
    )
  }
  async session() {
    const s = await this.admin<Session>('session')
    if (
      s.role !== 'maintainer' ||
      !s.scopes.length ||
      !['summary', 'changes'].every((k) => s.permissions.includes(k))
    )
      throw new HttpError(403, 'no_scope')
    return s
  }
  async login(user: string, password: string): Promise<Account> {
    const data = await this.request<Login>('/v1/login', { user, password }, false)
    if (typeof data.token !== 'string' || !data.token) throw new HttpError(0, 'invalid_session')
    this.token = data.token
    if (data.role !== 'maintainer' || !data.scopes?.length) {
      await this.logout()
      throw new HttpError(403, 'no_scope')
    }
    try {
      const s = await this.session()
      return { ...s, user: data.user, role: 'maintainer', enabled: true }
    } catch (e) {
      await this.logout().catch(() => {})
      throw e
    }
  }
  async logout() {
    const result = this.request('/v1/logout', {})
    this.token = ''
    await result
  }
  async nearby(b: Boot, campus: string, period: string, offset: number, query: string, version: string) {
    const params = new URLSearchParams({
      campus,
      day: b.day,
      period,
      offset: String(offset),
      kind: '周边',
      limit: '10',
      catalog_version: String(b.catalog_version),
      media_version: String(b.media_version),
      config_version: String(b.config_version),
      ...(query ? { q: query } : {}),
      ...(version ? { version } : {}),
    })
    const result = await this.request<{ version: string; items: Offer[]; total: number }>(
      '/v1/menus?' + params,
      undefined,
      false,
    )
    result.items.forEach(bindMedia)
    return result
  }
  async load(campus: string, requested: string) {
    const b = await this.request<Boot & { schema_version: number }>(
      '/v2/bootstrap?' + new URLSearchParams({ campus }),
      undefined,
      false,
    )
    if (b.schema_version !== 2) throw new Error('配置不兼容，停止加载')
    const period = requested || b.currentPeriod
    const params = new URLSearchParams({
      campus,
      day: b.day,
      period,
      catalog_version: String(b.catalog_version),
      config_version: String(b.config_version),
      media_version: String(b.media_version),
    })
    const [list, queue, summary, photos] = await Promise.all([
      this.request<{ items: Offer[] }>('/v1/catalog?' + params, undefined, false),
      this.admin<Batch<Change>>('changes', { campus, period, limit: '100' }),
      this.admin<Summary>('summary', { campus, day: b.day, period }),
      this.admin<Batch<unknown>>('media', { campus, status: 'pending', limit: '1' }),
    ])
    const seen = new Set<string>()
    while (queue.nextCursor) {
      if (seen.has(queue.nextCursor)) throw new HttpError(409, 'changed')
      seen.add(queue.nextCursor)
      const more = await this.admin<Batch<Change>>('changes', {
        campus,
        period,
        limit: '100',
        cursor: queue.nextCursor,
      })
      if (more.total !== queue.total) throw new HttpError(409, 'changed')
      queue.items.push(...more.items)
      queue.nextCursor = more.nextCursor
    }
    if (new Set(queue.items.map((x) => x.id)).size !== queue.total || list.items.length !== summary.total)
      throw new HttpError(409, 'changed')
    list.items.forEach(bindMedia)
    for (const x of queue.items) {
      bindMedia(x.item)
      if (x.old) bindMedia(x.old)
    }
    return {
      boot: b,
      summary,
      pendingPhotos: photos.total,
      offers: list.items,
      changes: queue.items.filter((x) => x.item.campus === campus),
      period,
    }
  }
  detail(id: string) {
    return this.admin<Change>('changes/' + encodeURIComponent(id))
  }
  review(id: string, ok: boolean, reason: string) {
    return this.request<Change>('/v1/changes/' + encodeURIComponent(id) + '/review', { ok, reason })
  }
  propose(id: string, operation: string, proof: string, row: Offer, day: string, period: string) {
    const { id: offer, revision, campus, place, stall, name, spec, price } = row
    return this.request<Change>('/v1/changes', {
      id,
      operation,
      proof,
      item: {
        id: offer,
        revision,
        campus,
        place,
        stall,
        name,
        spec,
        price,
        checked: day,
        period,
        kind: operation === '周边纠错' ? '周边' : '校内',
        tags: row.ingredientMode === 'verify' ? row.tags : [],
        knownFree: row.ingredientMode === 'verify' ? row.knownFree : [],
        ingredientMode: row.ingredientMode,
        stapleDeclaration: row.ingredientMode === 'verify' ? row.stapleDeclaration : undefined,
        ingredientProof: row.ingredientMode === 'verify' ? row.ingredientProof : undefined,
      },
    })
  }
}
