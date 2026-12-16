<script setup lang="ts">
import { QBtn } from 'quasar'

defineProps<{ page: number; more: boolean; loading: boolean }>()
defineEmits<{ prev: []; next: [] }>()
</script>
<template>
  <div class="row items-center justify-end q-gutter-sm">
    <q-btn
      flat
      dense
      icon="chevron_left"
      label="上一页"
      :disable="page === 1 || loading"
      @click="$emit('prev')"
    />
    <span aria-live="polite">第 {{ page }} 页</span>
    <q-btn
      flat
      dense
      icon-right="chevron_right"
      label="下一页"
      :disable="!more || loading"
      @click="$emit('next')"
    />
  </div>
</template>
