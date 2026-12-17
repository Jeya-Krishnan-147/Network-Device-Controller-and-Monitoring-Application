import DonutChart from './DonutChart.jsx';
import { buildSyncDistribution } from '../utils/dashboardUtils.js';

export default function SynchronizationStatusChart({ summary, loading }) {
  const segments = buildSyncDistribution(summary);

  return (
    <DonutChart
      title="Synchronization Status"
      subtitle="Controller desired vs device applied config"
      segments={segments}
      totalLabel="Tracked"
      emptyMessage="No synchronization records yet"
      loading={loading}
    />
  );
}
