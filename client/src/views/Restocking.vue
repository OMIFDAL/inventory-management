<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="budget-section">
        <div class="budget-control">
          <label for="budget-slider" class="budget-label">{{ t('restocking.budgetLabel') }}</label>
          <div class="budget-display">{{ formatCurrencyWithDecimals(budget, currentCurrency, 0) }}</div>
          <input
            id="budget-slider"
            type="range"
            :min="0"
            :max="maxBudget"
            :step="500"
            v-model.number="budget"
            class="budget-slider"
          />
          <div class="budget-range-labels">
            <span>{{ formatCurrencyWithDecimals(0, currentCurrency, 0) }}</span>
            <span>{{ formatCurrencyWithDecimals(maxBudget, currentCurrency, 0) }}</span>
          </div>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ formatCurrencyWithDecimals(budget, currentCurrency, 0) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.allocated') }}</div>
          <div class="stat-value">{{ formatCurrencyWithDecimals(allocated, currentCurrency, 0) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ formatCurrencyWithDecimals(remaining, currentCurrency, 0) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.itemsRecommended') }}</div>
          <div class="stat-value">{{ recommendedItems.length }}</div>
        </div>
      </div>

      <div v-if="confirmationMessage" class="confirmation-banner">
        <div class="confirmation-content">
          <div class="confirmation-title">{{ t('restocking.orderPlaced') }}</div>
          <div class="confirmation-details">
            <p>{{ t('restocking.orderNumber') }}: <strong>{{ confirmationMessage.order_number }}</strong></p>
            <p>{{ t('restocking.totalCost') }}: <strong>{{ formatCurrencyWithDecimals(confirmationMessage.total_cost, currentCurrency, 2) }}</strong></p>
            <p>{{ t('restocking.leadTime') }}: {{ confirmationMessage.lead_time_days }} {{ t('restocking.days') }}</p>
            <p>{{ t('restocking.expectedDelivery') }}: {{ formatDate(confirmationMessage.expected_delivery) }}</p>
          </div>
          <router-link to="/orders" class="view-orders-link">{{ t('restocking.viewOrders') }}</router-link>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendedItems') }} ({{ recommendedItems.length }})</h3>
        </div>
        <div v-if="recommendedItems.length === 0" class="empty-state">
          {{ t('restocking.emptyState') }}
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.item') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th>{{ t('restocking.table.quantity') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.lineTotal') }}</th>
                <th>{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendedItems" :key="item.sku">
                <td><strong>{{ item.sku }}</strong></td>
                <td>{{ item.name }}</td>
                <td>
                  <span :class="['badge', getTrendClass(item.trend)]">
                    {{ t(`trends.${item.trend}`) }}
                  </span>
                </td>
                <td>
                  {{ item.quantity }}
                  <span v-if="item.isPartial" class="partial-marker">{{ t('restocking.partial') }}</span>
                </td>
                <td>{{ formatCurrencyWithDecimals(item.unit_cost, currentCurrency, 2) }}</td>
                <td><strong>{{ formatCurrencyWithDecimals(item.line_total, currentCurrency, 2) }}</strong></td>
                <td>{{ item.lead_time_days }} {{ t('restocking.days') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="action-section">
        <button
          class="place-order-btn"
          :disabled="recommendedItems.length === 0 || submitting"
          @click="placeOrder"
        >
          {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
        </button>
      </div>

      <div v-if="submitError" class="error submit-error">{{ submitError }}</div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale } = useI18n()
    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(0)
    const maxBudget = ref(0)
    const submitting = ref(false)
    const submitError = ref(null)
    const confirmationMessage = ref(null)

    const loadForecasts = async () => {
      try {
        loading.value = true
        const data = await api.getDemandForecasts()
        forecasts.value = data

        // Calculate max budget based on candidates
        const candidates = getCandidates(data)
        const totalCost = candidates.reduce((sum, item) => {
          const quantity = item.forecasted_demand - item.current_demand
          return sum + (quantity * item.unit_cost)
        }, 0)

        // Round up to next 500
        maxBudget.value = Math.ceil(totalCost / 500) * 500

        // Set default budget to ~50% of max, rounded to step
        budget.value = Math.round((maxBudget.value * 0.5) / 500) * 500
      } catch (err) {
        error.value = 'Failed to load demand forecasts: ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Candidates are items where forecasted_demand > current_demand
    const getCandidates = (forecastData) => {
      return forecastData.filter(f => f.forecasted_demand > f.current_demand)
    }

    // Ranked candidates: sort by trend priority (increasing, stable, decreasing),
    // then by % growth descending
    const rankedCandidates = computed(() => {
      const candidates = getCandidates(forecasts.value)

      const trendPriority = {
        'increasing': 1,
        'stable': 2,
        'decreasing': 3
      }

      return candidates.sort((a, b) => {
        // First sort by trend priority
        const trendCompare = trendPriority[a.trend] - trendPriority[b.trend]
        if (trendCompare !== 0) return trendCompare

        // Then by % growth descending
        const growthA = (a.forecasted_demand - a.current_demand) / a.current_demand
        const growthB = (b.forecasted_demand - b.current_demand) / b.current_demand
        return growthB - growthA
      })
    })

    // Recommendation algorithm:
    // Walk ranked candidates with remaining budget.
    // If full line cost fits, take all of it.
    // Otherwise take floor(remaining / unit_cost) units if >= 1, then STOP.
    // Round money to cents to avoid float drift.
    const recommendedItems = computed(() => {
      const items = []
      let remaining = Math.round(budget.value * 100) / 100 // Round to cents

      for (const candidate of rankedCandidates.value) {
        const neededQuantity = candidate.forecasted_demand - candidate.current_demand
        const lineCost = Math.round(neededQuantity * candidate.unit_cost * 100) / 100

        if (lineCost <= remaining) {
          // Take all of it
          items.push({
            sku: candidate.item_sku,
            name: candidate.item_name,
            trend: candidate.trend,
            quantity: neededQuantity,
            unit_cost: candidate.unit_cost,
            line_total: lineCost,
            lead_time_days: candidate.lead_time_days,
            isPartial: false
          })
          remaining = Math.round((remaining - lineCost) * 100) / 100
        } else {
          // Take partial if at least 1 unit
          const partialQuantity = Math.floor(remaining / candidate.unit_cost)
          if (partialQuantity >= 1) {
            const partialCost = Math.round(partialQuantity * candidate.unit_cost * 100) / 100
            items.push({
              sku: candidate.item_sku,
              name: candidate.item_name,
              trend: candidate.trend,
              quantity: partialQuantity,
              unit_cost: candidate.unit_cost,
              line_total: partialCost,
              lead_time_days: candidate.lead_time_days,
              isPartial: true
            })
            // STOP - do not skip ahead to cheaper items
            break
          } else {
            // Can't afford even 1 unit, stop
            break
          }
        }
      }

      return items
    })

    const allocated = computed(() => {
      return recommendedItems.value.reduce((sum, item) => sum + item.line_total, 0)
    })

    const remaining = computed(() => {
      return Math.round((budget.value - allocated.value) * 100) / 100
    })

    const getTrendClass = (trend) => {
      const trendMap = {
        'increasing': 'success',
        'stable': 'info',
        'decreasing': 'danger'
      }
      return trendMap[trend] || 'info'
    }

    const formatDate = (dateString) => {
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return new Date(dateString).toLocaleDateString(locale, {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    const placeOrder = async () => {
      if (recommendedItems.value.length === 0) return

      try {
        submitting.value = true
        submitError.value = null

        const payload = {
          budget: budget.value,
          items: recommendedItems.value.map(item => ({
            sku: item.sku,
            quantity: item.quantity
          }))
        }

        const response = await api.createRestockOrder(payload)
        confirmationMessage.value = response

        // Reset budget after successful order
        budget.value = Math.round((maxBudget.value * 0.5) / 500) * 500
      } catch (err) {
        submitError.value = err.response?.data?.detail || err.message
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadForecasts)

    return {
      t,
      currentCurrency,
      loading,
      error,
      budget,
      maxBudget,
      recommendedItems,
      allocated,
      remaining,
      submitting,
      submitError,
      confirmationMessage,
      formatCurrency,
      formatCurrencyWithDecimals,
      getTrendClass,
      formatDate,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-section {
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 2rem;
  margin-bottom: 2rem;
}

.budget-control {
  max-width: 600px;
  margin: 0 auto;
}

.budget-label {
  display: block;
  font-size: 0.875rem;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 0.5rem;
}

.budget-display {
  font-size: 2.5rem;
  font-weight: 700;
  color: #0f172a;
  text-align: center;
  margin-bottom: 1rem;
}

.budget-slider {
  width: 100%;
  height: 8px;
  border-radius: 5px;
  background: #e2e8f0;
  outline: none;
  -webkit-appearance: none;
  margin-bottom: 0.5rem;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #3b82f6;
  cursor: pointer;
  transition: all 0.2s;
}

.budget-slider::-webkit-slider-thumb:hover {
  background: #2563eb;
  transform: scale(1.1);
}

.budget-slider::-moz-range-thumb {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #3b82f6;
  cursor: pointer;
  border: none;
  transition: all 0.2s;
}

.budget-slider::-moz-range-thumb:hover {
  background: #2563eb;
  transform: scale(1.1);
}

.budget-range-labels {
  display: flex;
  justify-content: space-between;
  font-size: 0.813rem;
  color: #64748b;
}

.empty-state {
  padding: 3rem 2rem;
  text-align: center;
  color: #64748b;
  font-size: 1rem;
}

.action-section {
  margin-top: 2rem;
  text-align: center;
}

.place-order-btn {
  background: #10b981;
  color: white;
  border: none;
  padding: 0.875rem 2rem;
  font-size: 1rem;
  font-weight: 600;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s;
}

.place-order-btn:hover:not(:disabled) {
  background: #059669;
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(16, 185, 129, 0.3);
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
  transform: none;
}

.partial-marker {
  display: inline-block;
  margin-left: 0.5rem;
  padding: 0.125rem 0.5rem;
  background: #fef3c7;
  color: #92400e;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: 4px;
}

.confirmation-banner {
  background: #d1fae5;
  border: 1px solid #10b981;
  border-radius: 10px;
  padding: 1.5rem;
  margin-bottom: 2rem;
}

.confirmation-content {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.confirmation-title {
  font-size: 1.25rem;
  font-weight: 700;
  color: #059669;
}

.confirmation-details {
  color: #0f172a;
}

.confirmation-details p {
  margin: 0.25rem 0;
}

.view-orders-link {
  display: inline-block;
  margin-top: 0.5rem;
  color: #3b82f6;
  font-weight: 600;
  text-decoration: none;
  transition: color 0.2s;
}

.view-orders-link:hover {
  color: #2563eb;
  text-decoration: underline;
}

.submit-error {
  margin-top: 1rem;
  padding: 1rem;
  background: #fee2e2;
  border: 1px solid #ef4444;
  border-radius: 8px;
  color: #dc2626;
}
</style>
