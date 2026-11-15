import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppErrorBoundary } from './components/AppErrorBoundary';
import { LoginGate } from './components/LoginGate';
import { Shell } from './components/shell/Shell';
import Overview from './pages/Overview';
import Devices from './pages/Devices';
import DeviceDetail from './pages/DeviceDetail';
import LiveMonitoring from './pages/LiveMonitoring';
import NetworkHealth from './pages/NetworkHealth';
import Alerts from './pages/Alerts';
import Troubleshooting from './pages/Troubleshooting';
import Events from './pages/Events';
import RemoteManagement from './pages/RemoteManagement';
import Settings from './pages/Settings';
import { SubnetDashboard } from './pages/subnets/SubnetDashboard';
export default function App() {
    return (_jsx(AppErrorBoundary, { children: _jsx(LoginGate, { children: _jsx(BrowserRouter, { children: _jsx(Routes, { children: _jsxs(Route, { element: _jsx(Shell, {}), children: [_jsx(Route, { index: true, element: _jsx(Overview, {}) }), _jsx(Route, { path: "devices", element: _jsx(Devices, {}) }), _jsx(Route, { path: "devices/:agentId", element: _jsx(DeviceDetail, {}) }), _jsx(Route, { path: "live", element: _jsx(LiveMonitoring, {}) }), _jsx(Route, { path: "network", element: _jsx(NetworkHealth, {}) }), _jsx(Route, { path: "alerts", element: _jsx(Alerts, {}) }), _jsx(Route, { path: "troubleshooting", element: _jsx(Troubleshooting, {}) }), _jsx(Route, { path: "events", element: _jsx(Events, {}) }), _jsx(Route, { path: "remote", element: _jsx(RemoteManagement, {}) }), _jsx(Route, { path: "settings", element: _jsx(Settings, {}) }), _jsx(Route, { path: "subnets", element: _jsx(SubnetDashboard, {}) }), _jsx(Route, { path: "fleet", element: _jsx(Navigate, { to: "/", replace: true }) }), _jsx(Route, { path: "*", element: _jsx(Navigate, { to: "/", replace: true }) })] }) }) }) }) }));
}
