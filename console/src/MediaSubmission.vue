<script setup lang="ts">
import { ref } from 'vue'
import { ElDrawer } from 'element-plus'
import {
  actor,
  boot,
  busy,
  drawer,
  modalError,
  service,
  report,
  summary,
  confirmAction,
  refresh,
  show,
} from './store'
import type { Offer } from './domain'
import { when, confirmedWrite } from './operations'
const target = ref<Offer>(),
  preview = ref(''),
  author = ref(''),
  note = ref(''),
  date = ref(''),
  agree = ref(false),
  days = ref(30)
const reading = ref(false)
let attempt = 0,
  lastId = '',
  lastBody = ''
function close() {
  clear()
  show('')
}
function clear() {
  attempt++
  preview.value = ''
  author.value = ''
  date.value = ''
  note.value = ''
  agree.value = false
  days.value = 30
  reading.value = false
  lastId = ''
  lastBody = ''
}
function open(item: Offer, flag = false) {
  clear()
  target.value = item
  show(flag ? '错图反馈' : '上传实拍')
}
defineExpose({ open })
async function convert(event: Event) {
  const f = (event.target as HTMLInputElement).files?.[0],
    id = ++attempt
  preview.value = ''
  reading.value = false
  modalError.value = ''
  if (!f) return
  if (f.size > 10 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(f.type)) {
    modalError.value = '请选择 10 MB 以内的 JPEG、PNG 或 WebP 图片'
    return
  }
  reading.value = true
  try {
    const bitmap = await createImageBitmap(f)
    try {
      if (id !== attempt) return
      const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height))
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round(bitmap.width * scale))
      canvas.height = Math.max(1, Math.round(bitmap.height * scale))
      const ctx = canvas.getContext('2d')!
      ctx.fillStyle = '#fff'
      ctx.fillRect(0, 0, canvas.width, canvas.height)
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
      // Re-encode pixels, never forward source EXIF or the file name.
      const image = canvas.toDataURL('image/jpeg', 0.86)
      if (image.length > 1398000) throw Error()
      preview.value = image
    } finally {
      bitmap.close()
    }
  } catch {
    if (id === attempt) modalError.value = '图片无法解码或压缩后仍过大，请换一张'
  } finally {
    if (id === attempt) reading.value = false
  }
}
function send() {
  const o = target.value,
    b = boot.value,
    now = summary.value?.asOf
  if (!o || !b || !now) return
  const reporting = drawer.value === '错图反馈'
  if (!note.value.trim()) {
    modalError.value = '请填写本次核对依据'
    return
  }
  const capturedAt = Date.parse(date.value + 'T00:00:00+08:00') / 1000
  if (
    !reporting &&
    (!agree.value || !preview.value || !author.value.trim() || !capturedAt || capturedAt > now)
  ) {
    modalError.value = '请核实实拍图片、署名、日期和授权'
    return
  }
  const payload = {
    offer: o.id,
    base: b.media_version,
    revision: o.revision,
    operation: reporting ? 'report' : 'submit',
    reason: note.value.trim(),
    photo: reporting
      ? undefined
      : {
          kind: '本店实拍',
          author: author.value.trim(),
          license: '作者授权',
          consent: true,
          capturedAt,
          validUntil: now + days.value * 86400,
          jpeg: preview.value.split(',')[1],
        },
  }
  const body = JSON.stringify(payload)
  if (body !== lastBody) {
    lastId = crypto.randomUUID()
    lastBody = body
  }
  const id = lastId
  confirmAction(
    '确认提交？',
    o.place + ' · ' + o.stall + ' · ' + o.name + '，由另一名维护者审核。',
    async () => {
      const saved = await confirmedWrite(() =>
        service().admin<{ id: string }>('media-changes', {}, { id, ...payload }),
      )
      if (saved.id !== id) throw Error('结果未确认，请刷新核对')
      await refresh()
      if (actor.value) report('已提交，等待审核')
    },
  )
}
</script>
<template>
  <ElDrawer
    :model-value="['错图反馈', '上传实拍'].includes(drawer)"
    size="min(480px,100%)"
    :title="drawer"
    @close="close"
    destroy-on-close
  >
    <template v-if="target">
      <h2>{{ target.name }} · {{ target.spec }}</h2>
      <p>{{ target.place }} · {{ target.stall }}</p>
      <template v-if="drawer === '上传实拍'">
        <label
          >选择实拍图片<input type="file" accept="image/png,image/jpeg,image/webp" @change="convert"
        /></label>
        <img v-if="preview" :src="preview" alt="上传预览" />
        <label>拍摄日期<input type="date" :max="boot?.day" v-model="date" /></label>
        <label>公开署名<input v-model="author" maxlength="32" /></label>
        <label
          >授权天数<select v-model="days">
            <option v-for="n in [7, 30, 90, 365]" :value="n" :key="n">{{ n }} 天</option>
          </select></label
        >
        <p>授权截至 {{ when((summary?.asOf || 0) + days * 86400) }}</p>
        <label class="check"
          ><input
            type="checkbox"
            v-model="agree"
          />本人拍摄并授权食间展示。已核对菜品与规格，画面不含人脸、票据或个人信息。</label
        >
      </template>
      <img v-else-if="target.media" :src="target.media.url" alt="原绑定图片" />
      <label>核对依据<input v-model="note" maxlength="160" /></label>
      <p v-if="modalError" class="warning">{{ modalError }}</p>
    </template>
    <template #footer
      ><button class="btn solid" :disabled="busy || reading" @click="send">提交审核</button></template
    >
  </ElDrawer>
</template>
<style scoped>
img {
  display: block;
  max-width: 100%;
  max-height: 260px;
  margin: 10px auto;
}
</style>
