<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading && !initialized" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error && !initialized" class="error">{{ error }}</div>
    <div v-else>
      <div v-if="error" class="error">{{ error }}</div>

      <div v-if="placedOrder" class="confirmation">
        <strong>{{ t('restocking.orderPlaced') }}</strong>
        <div class="confirmation-details">
          <span>{{ t('restocking.orderNumber') }}: <strong>{{ placedOrder.order_number }}</strong></span>
          <span>{{ t('restocking.leadTime') }}: <strong>{{ t('restocking.days', { count: placedOrder.lead_time_days }) }}</strong></span>
          <span>{{ t('restocking.expectedDelivery') }}: <strong>{{ formatDate(placedOrder.expected_delivery) }}</strong></span>
        </div>
        <router-link to="/orders" class="confirmation-link">{{ t('restocking.viewOrders') }}</router-link>
      </div>

      <div class="card budget-card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budget') }}: {{ formatMoney(budget) }}</h3>
        </div>
        <input
          v-model.number="budget"
          type="range"
          class="budget-slider"
          min="0"
          :max="maxBudget"
          step="1000"
        />
        <div class="budget-scale">
          <span>{{ formatMoney(0) }}</span>
          <span>{{ formatMoney(maxBudget) }}</span>
        </div>
        <div class="summary">
          <div class="summary-item">
            <span class="summary-label">{{ t('restocking.selectedTotal') }}</span>
            <span class="summary-value">{{ formatMoney(selectedTotal) }}</span>
          </div>
          <div class="summary-item">
            <span class="summary-label">{{ t('restocking.budget') }}</span>
            <span class="summary-value">{{ formatMoney(budget) }}</span>
          </div>
          <div class="summary-item">
            <span class="summary-label">{{ t('restocking.remaining') }}</span>
            <span class="summary-value">{{ formatMoney(budget - selectedTotal) }}</span>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ items.length }})</h3>
          <button
            class="place-order-btn"
            :disabled="selectedItems.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
          </button>
        </div>
        <div v-if="items.length === 0" class="empty-state">{{ t('restocking.noRecommendations') }}</div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th class="col-check">{{ t('restocking.table.select') }}</th>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.name') }}</th>
                <th>{{ t('restocking.table.quantity') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.lineCost') }}</th>
                <th>{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in items" :key="item.sku">
                <td class="col-check"><input type="checkbox" v-model="checkedSkus" :value="item.sku" /></td>
                <td><strong>{{ item.sku }}</strong></td>
                <td>{{ translateProductName(item.name) }}</td>
                <td>{{ item.quantity }}</td>
                <td>{{ formatMoney(item.unit_cost) }}</td>
                <td><strong>{{ formatMoney(item.line_cost) }}</strong></td>
                <td>{{ item.lead_time_days }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    const currencySymbol = computed(() => (currentCurrency.value === 'JPY' ? '¥' : '$'))

    const loading = ref(true)
    const initialized = ref(false)
    const error = ref(null)
    const submitting = ref(false)
    const placedOrder = ref(null)

    const budget = ref(0)
    const maxBudget = ref(0)
    const items = ref([])
    const checkedSkus = ref([])

    const formatMoney = (value) => {
      return `${currencySymbol.value}${Number(value || 0).toLocaleString(undefined, { maximumFractionDigits: 2 })}`
    }

    const formatDate = (dateString) => {
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return dateString
      return date.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
        year: 'numeric', month: 'short', day: 'numeric'
      })
    }

    const selectedItems = computed(() => items.value.filter(i => checkedSkus.value.includes(i.sku)))
    const selectedTotal = computed(() => selectedItems.value.reduce((sum, i) => sum + i.line_cost, 0))

    // Guards against out-of-order responses when the slider moves quickly
    let requestId = 0

    const loadRecommendations = async () => {
      const myId = ++requestId
      try {
        loading.value = true
        error.value = null
        const res = await api.getRestockingRecommendations(budget.value)
        if (myId !== requestId) return
        maxBudget.value = res.max_budget
        items.value = res.items
        // Reset to all-checked whenever recommendations reload
        checkedSkus.value = res.items.map(i => i.sku)
      } catch (err) {
        if (myId !== requestId) return
        error.value = t('restocking.loadError') + err.message
      } finally {
        if (myId === requestId) loading.value = false
      }
    }

    // Slider max is unknown until the server reports max_budget, so fetch with budget 0 first
    const init = async () => {
      await loadRecommendations()
      if (!error.value) {
        // Default to about half of max, rounded to the slider step
        budget.value = Math.round(maxBudget.value / 2 / 1000) * 1000
        await loadRecommendations()
      }
      initialized.value = true
    }

    let debounceTimer = null
    watch(budget, () => {
      if (!initialized.value) return
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(loadRecommendations, 300)
    })
    onBeforeUnmount(() => clearTimeout(debounceTimer))

    const placeOrder = async () => {
      if (selectedItems.value.length === 0 || submitting.value) return
      try {
        submitting.value = true
        error.value = null
        placedOrder.value = await api.createRestockingOrder({
          budget: budget.value,
          items: selectedItems.value.map(({ sku, name, quantity, unit_cost }) => ({ sku, name, quantity, unit_cost }))
        })
        await loadRecommendations()
      } catch (err) {
        error.value = t('restocking.submitError') + (err.response?.data?.detail || err.message)
      } finally {
        submitting.value = false
      }
    }

    onMounted(init)

    return {
      t, loading, initialized, error, submitting, placedOrder,
      budget, maxBudget, items, checkedSkus, selectedItems, selectedTotal,
      formatMoney, formatDate, placeOrder, translateProductName
    }
  }
}
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.5rem;
}

.budget-slider {
  width: 100%;
  accent-color: #3b82f6;
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  font-size: 0.813rem;
  color: #64748b;
  margin-bottom: 1rem;
}

.summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 1rem;
  padding-top: 1rem;
  border-top: 1px solid #f1f5f9;
}

.summary-item {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.summary-label {
  font-size: 0.75rem;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.summary-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.place-order-btn {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.col-check {
  width: 70px;
  text-align: center;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
}

.confirmation {
  background: #d1fae5;
  border: 1px solid #10b981;
  border-left: 4px solid #10b981;
  border-radius: 10px;
  color: #065f46;
  padding: 1rem 1.5rem;
  margin-bottom: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.confirmation-details {
  display: flex;
  flex-wrap: wrap;
  gap: 1.5rem;
  font-size: 0.875rem;
}

.confirmation-link {
  color: #2563eb;
  font-weight: 600;
  font-size: 0.875rem;
}
</style>
