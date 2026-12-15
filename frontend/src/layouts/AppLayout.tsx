import {NavLink, Outlet} from 'react-router-dom'
import "./AppLayout.css"

const navigation = [
    {
        label: "Dashboard",
        path:'/'
    },
    {
        label: "Applications",
        path:'/applications'
    },
    {
        label: "Settings",
        path:'/settings'
    },
]

function AppLayout(){
    return (
        <div className="app-layout">
        <header className="app-brand">
            <img
            src="/favicon.svg"
            width="36"
            height="36"
            alt=""
            />
            <span>Kairo</span>
        </header>

        <nav className="app-nav" aria-label="Main navigation">
            {navigation.map((item) => (
            <NavLink
                key={item.path}
                to={item.path}
                end={item.path === '/'}
                className={({ isActive }) =>
                isActive
                    ? 'nav-link nav-link--active'
                    : 'nav-link'
                }
            >
                {item.label}
            </NavLink>
            ))}
        </nav>

        <main className="app-content">
            <Outlet />
        </main>
        </div> 
    )
}

export default AppLayout