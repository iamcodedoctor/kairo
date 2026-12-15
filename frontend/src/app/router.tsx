import { createBrowserRouter } from "react-router-dom";
import AppLayout from "../layouts/AppLayout";
import DashboardPage from "../pages/DashboardPage";
import ApplicationsPage from "../pages/ApplicationsPage";
import SettingsPage from "../pages/SettingsPage";
import NotFoundPage from "../pages/NotFoundPage";

export const router = createBrowserRouter(
    [
        {
            path:'/',
            element: <AppLayout />,
            children: [
                {
                    index: true,
                    element: <DashboardPage />
                },
                {
                    path:'applications',
                    element:<ApplicationsPage />
                },
                {
                    path: 'settings',
                    element: <SettingsPage />
                },
                {
                    path:'*',
                    element:<NotFoundPage />
                }
            ]
        }
    ]
)