<script setup lang="ts">
import { type Diff, display, label } from './operations'
defineProps<{ diff?: Diff[] }>()
</script>
<template>
  <div class="change-diff" v-for="d in diff" :key="d.field">
    <h3>{{ label(d.field) }} {{ d.unit ? '（' + d.unit + '）' : '' }}</h3>
    <div class="compare">
      <div>
        原值<strong>{{ display(d.before) }}</strong>
      </div>
      <span>→</span>
      <div>
        新值<strong>{{ display(d.after) }}</strong>
      </div>
    </div>
  </div>
</template>
<style scoped>
.change-diff .compare strong {
  font-size: 14px;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.7;
}
</style>
