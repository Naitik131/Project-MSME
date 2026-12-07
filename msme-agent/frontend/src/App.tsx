import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { FileStack } from 'lucide-react'
import { AppLayout } from './components/layout/AppLayout'
import { ConversationDetailPage } from './pages/ConversationDetailPage'
import { ConversationsPage } from './pages/ConversationsPage'
import { CustomerDetailPage } from './pages/CustomerDetailPage'
import { CustomersPage } from './pages/CustomersPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { OverviewPage } from './pages/OverviewPage'
import { PlaceholderPage } from './pages/PlaceholderPage'
import { InsightsPage } from './pages/InsightsPage'
import { TasksPage } from './pages/TasksPage'
import { IntegrationsPage } from './pages/IntegrationsPage'
import { HomePage } from './pages/HomePage'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
          <Route path="analysis" element={<OverviewPage />} />
          <Route path="customers" element={<CustomersPage />} />
          <Route path="customers/:customerId" element={<CustomerDetailPage />} />
          <Route path="conversations" element={<ConversationsPage />} />
          <Route path="conversations/:conversationId" element={<ConversationDetailPage />} />
          <Route path="tasks" element={<TasksPage />} />
          <Route path="insights" element={<InsightsPage />} />
          <Route path="integrations" element={<IntegrationsPage />} />
          <Route
            path="records"
            element={
              <PlaceholderPage
                title="Business Records"
                description="Orders, quotations, payments and deliveries."
                icon={FileStack}
                plannedItems={[
                  'Orders and quotations',
                  'Payments and outstanding balances',
                  'Delivery status',
                ]}
              />
            }
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
