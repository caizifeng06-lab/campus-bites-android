<script setup lang="ts">
import { computed, useId } from 'vue'
const props = defineProps<{ series: number[]; color: string }>()
const id = useId()
const path = computed(() => {
  let d = ''
  props.series.forEach((v, i) => {
    const x = i * 10,
      y = 42 - v
    d += i
      ? ' C' + (x - 5) + ' ' + (42 - props.series[i - 1]) + ' ' + (x - 4) + ' ' + y + ' ' + x + ' ' + y
      : 'M0 ' + y
  })
  return d
})
</script>
<template>
  <svg class="spark" viewBox="0 0 120 48" aria-hidden="true">
    <defs>
      <linearGradient :id="id" x2="0" y2="1">
        <stop :stop-color="color" stop-opacity=".22" />
        <stop offset="1" :stop-color="color" stop-opacity=".01" />
      </linearGradient>
    </defs>
    <path :d="path + ' L120 48 L0 48Z'" :fill="'url(#' + id + ')'" />
    <path :d="path" :stroke="color" stroke-width="2.4" fill="none" stroke-linecap="round" />
  </svg>
</template>
