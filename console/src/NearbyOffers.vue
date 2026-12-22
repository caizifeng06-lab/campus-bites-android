<script setup lang="ts">
import { ref } from 'vue'
import { type Offer, price } from './domain'
import { boot, site, meal, service } from './store'
import { usePanel } from './operations'
import Photo from './Photo.vue'
const emit = defineEmits<{ detail: [Offer]; edit: [Offer] }>()
const { run, loading, failure } = usePanel<Offer>()
const query = ref(''),
  offers = ref<Offer[]>([]),
  offset = ref(0),
  total = ref(0)
let version = '',
  term = ''
function load(n?: number) {
  if (n === undefined) {
    version = ''
    term = query.value.trim()
  }
  offset.value = n ?? 0
  offers.value = []
  total.value = 0
  run(
    () => service().nearby(boot.value!, site.value, meal.value, offset.value, term, version),
    (r) => {
      version = r.version
      offers.value = r.items
      total.value = r.total
    },
  )
}
load()
</script>
<template>
  <section class="card management">
    <div class="card-title">
      <h2>周边参考菜品</h2>
      <em>{{ total }}</em>
      <div class="spacer" />
      <form @submit.prevent="load()" class="actions">
        <label><input v-model="query" placeholder="搜索商家或菜品" /></label><button class="btn">查询</button>
      </form>
    </div>
    <p class="notice">仅维护商家与菜品参考价。申请通过后不会将商品加入校内当餐供应。</p>
    <div class="empty" v-if="loading">正在读取</div>
    <div class="empty" v-else-if="failure">
      {{ failure }}<button class="btn" @click="load()">重新读取</button>
    </div>
    <div class="empty" v-else-if="!offers.length">暂无符合条件的菜品</div>
    <div class="scroll" v-else>
      <table>
        <thead>
          <tr>
            <th>菜品</th>
            <th>店名</th>
            <th>参考价</th>
            <th>店铺评分</th>
            <th>菜品评分</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="o in offers" :key="o.id">
            <td>
              <button class="dish" @click="emit('detail', o)"><Photo :media="o.media" />{{ o.name }}</button>
            </td>
            <td>{{ o.place }}</td>
            <td>{{ price(o.price) }}</td>
            <td>{{ o.placeRatingSummary?.average ?? o.placeRatingSummary?.sample }}</td>
            <td>{{ o.ratingSummary?.average ?? o.ratingSummary?.sample }}</td>
            <td>
              <button class="link" :disabled="meal !== boot?.currentPeriod" @click="emit('edit', o)">
                纠正参考价
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-if="total" class="pager">
      第 {{ offset / 10 + 1 }} 页 · 共 {{ total }} 项
      <div class="actions">
        <button class="btn" :disabled="offset === 0" @click="load(offset - 10)">上一页</button
        ><button class="btn" :disabled="offset + 10 >= total" @click="load(offset + 10)">下一页</button>
      </div>
    </div>
  </section>
</template>
