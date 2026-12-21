import type { Account, Boot, Change, Offer } from './domain'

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
          503: '隔离服务未就绪',
        } as Record<number, string>
      )[status] || '服务连接失败，写入结果请重读核对',
    )
  }
}
type Login = Account & { token: string; expires: number }
export class LabApi {
  private token = ''
  private async request<T>(path: string, body?: unknown, auth = true): Promise<T> {
    const headers: Record<string, string> = {}
    if (auth && this.token) headers.Authorization = 'Bearer ' + this.token
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    let res: Response
    try {
      res = await fetch('/_lab' + path, {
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
  async login(user: string, password: string): Promise<Account> {
    const data = await this.request<Login>('/v1/login', { user, password }, false)
    this.token = data.token
    if (data.role !== 'maintainer' || !data.scopes?.length) {
      await this.logout()
      throw new HttpError(403, 'no_scope')
    }
    return { user: data.user, role: data.role, scopes: data.scopes, enabled: true }
  }
  async logout() {
    const result = this.request('/v1/logout', {})
    this.token = ''
    await result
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
    const [list, queue] = await Promise.all([
      this.request<{ items: Offer[] }>('/v1/catalog?' + params, undefined, false),
      this.request<{ items: Change[] }>('/v1/changes'),
    ])
    const clean = (o: Offer) => {
      if (o.media) {
        o.media = /^\/v2\/media\/[\w-]+\/\d+\/[a-f0-9]{64}$/.test(o.media.url)
          ? { ...o.media, url: '/_lab' + o.media.url }
          : null
      }
    }
    list.items.forEach(clean)
    for (const x of queue.items) {
      clean(x.item)
      if (x.old) clean(x.old)
    }
    return {
      boot: b,
      offers: list.items,
      changes: queue.items.filter((x) => x.item.campus === campus),
      period,
    }
  }
  detail(id: string) {
    return this.request<Change>('/v1/changes/' + encodeURIComponent(id))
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
        kind: '校内',
        tags: [],
        knownFree: [],
      },
    })
  }
}
