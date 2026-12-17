import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { IntegrationProvider } from './context/IntegrationContext';
import { AppShell } from './components/AppShell';
import { DashboardPage } from './pages/DashboardPage';
import { ConnectAppPage } from './pages/ConnectAppPage';
import { ConfigurePage } from './pages/ConfigurePage';
import { CodeGenerationPage } from './pages/CodeGenerationPage';
import { SecurityScanPage } from './pages/SecurityScanPage';
import { SandboxTestingPage } from './pages/SandboxTestingPage';
import { DebugFixPage } from './pages/DebugFixPage';
import { DeploymentPage } from './pages/DeploymentPage';
import { MonitoringPage } from './pages/MonitoringPage';
import { AuditLogsPage } from './pages/AuditLogsPage';

export default function App() {
  return (
    <IntegrationProvider>
      <BrowserRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/connect" element={<ConnectAppPage />} />
            <Route path="/configure" element={<ConfigurePage />} />
            <Route path="/code" element={<CodeGenerationPage />} />
            <Route path="/security" element={<SecurityScanPage />} />
            <Route path="/sandbox" element={<SandboxTestingPage />} />
            <Route path="/debug" element={<DebugFixPage />} />
            <Route path="/deploy" element={<DeploymentPage />} />
            <Route path="/monitoring" element={<MonitoringPage />} />
            <Route path="/audit-logs" element={<AuditLogsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </IntegrationProvider>
  );
}
