import ShadowInbox from '../pages/ShadowInbox'
import HistoryPage from '../pages/HistoryPage'
import EvaluationPage from '../pages/EvaluationPage'
import { createBrowserRouter } from 'react-router-dom'
import AppLayout from '../layouts/AppLayout'
import DashboardPage from '../pages/DashboardPage'
import ApplicationsPage from '../pages/ApplicationsPage'
import MailboxTestPage from '../pages/MailboxTestPage'
import SettingsPage from '../pages/SettingsPage'
import NotFoundPage from '../pages/NotFoundPage'

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppLayout />,
    children: [
      {
        index: true,
        element: <DashboardPage />,
      },
      {
        path: 'applications',
        element: <ApplicationsPage key="applications" />,
      },
      {
        path: 'review',
        element: <ApplicationsPage key="review" mode="review" />,
      },
      {
        path: 'archive',
        element: <ApplicationsPage key="archive" mode="archive" />,
      },
      {
        path: 'settings',
        element: <SettingsPage />,
      },
      ...(import.meta.env.VITE_EVALUATION === '1'
        ? [
            { path: 'evaluation', element: <EvaluationPage /> },
            { path: 'evaluation/history', element: <HistoryPage /> },
          ]
        : []),
      { path: 'gmail-preview', element: <ShadowInbox /> },
      ...(import.meta.env.VITE_FOLLOWUPS === '1'
        ? [{ path: 'mailbox-test/history', element: <HistoryPage live /> }]
        : []),
      ...(import.meta.env.VITE_MAIL_TEST === '1'
        ? [{ path: 'mailbox-test', element: <MailboxTestPage /> }]
        : import.meta.env.VITE_FOLLOWUPS === '1'
          ? [{ path: 'mailbox-test', element: <HistoryPage live /> }]
          : []),
      {
        path: '*',
        element: <NotFoundPage />,
      },
    ],
  },
])
