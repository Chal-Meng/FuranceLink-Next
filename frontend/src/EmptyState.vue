<script setup lang="ts">
import { QIcon, QSkeleton } from 'quasar'

defineProps<{ message: string; loading?: boolean }>()
</script>
<template>
  <div v-if="loading" class="q-pa-md" aria-busy="true">
    <q-skeleton type="text" width="35%" />
    <q-skeleton height="140px" class="q-mt-md" />
  </div>
  <div v-else class="column items-center q-gutter-sm q-pa-md" role="status">
    <q-icon name="inbox" size="32px" />
    <div>{{ message }}</div>
    <slot />
  </div>
</template>
