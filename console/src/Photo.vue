<script setup lang="ts">
import { ref, watch } from 'vue'
import { ImageOff } from 'lucide-vue-next'
import type { Media } from './domain'
const props = defineProps<{ media?: Media | null }>()
const failed = ref(false)
watch(
  () => props.media?.url,
  () => (failed.value = false),
)
</script>
<template>
  <span class="photo" :title="media?.kind || '暂无图片'"
    ><img v-if="media?.url && !failed" :src="media.url" :alt="media.kind" @error="failed = true" /><ImageOff
      v-else
      :size="17"
      aria-label="暂无图片"
  /></span>
</template>
