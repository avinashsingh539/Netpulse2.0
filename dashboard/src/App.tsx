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
  return (
    <AppErrorBoundary>
    <LoginGate>
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Overview />} />
          <Route path="devices" element={<Devices />} />
          <Route path="devices/:agentId" element={<DeviceDetail />} />
          <Route path="live" element={<LiveMonitoring />} />
          <Route path="network" element={<NetworkHealth />} />
          <Route path="alerts" element={<Alerts />} />
          <Route path="troubleshooting" element={<Troubleshooting />} />
          <Route path="events" element={<Events />} />
          <Route path="remote" element={<RemoteManagement />} />
          <Route path="settings" element={<Settings />} />
          <Route path="subnets" element={<SubnetDashboard />} />
          <Route path="fleet" element={<Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
    </LoginGate>
    </AppErrorBoundary>
  );
}
