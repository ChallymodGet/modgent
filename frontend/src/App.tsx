import { useEffect, useState } from 'react';
import { apiRequest, errorMessage } from './utils/api';
import type { AppConfig } from './types';
import { EmptyState, LoadingState } from './components/ui/Surface';
import MainLayout from './pages/MainLayout';
import { HostedAuth } from './components/HostedAuth';

/** Loads what the server can do (local or hosted) before anything else renders. */
export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<AppConfig>('GET', '/config')
      .then(setConfig)
      .catch((err) => setError(errorMessage(err, 'Could not reach the server.')));
  }, []);

  if (error) {
    return (
      <div className="grid h-dvh place-items-center bg-canvas p-6">
        <EmptyState message={error} />
      </div>
    );
  }
  if (!config) {
    return (
      <div className="h-dvh bg-canvas p-6">
        <LoadingState />
      </div>
    );
  }
  if (config.auth) {
    return (
      <HostedAuth publishableKey={config.auth.publishable_key}>
        {(account) => <MainLayout config={config} account={account} />}
      </HostedAuth>
    );
  }
  return <MainLayout config={config} />;
}
