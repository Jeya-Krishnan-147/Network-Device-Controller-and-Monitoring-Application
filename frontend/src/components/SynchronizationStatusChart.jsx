import DonutChart from './DonutChart.jsx';
import { buildSyncDistribution } from '../utils/dashboardUtils.js';

export default function SynchronizationStatusChart({
  summary,
  loading,
  title = 'Synchronization Status',
  subtitle = 'Controller desired vs device applied config',
  totalLabel = 'Tracked',
}) {
  const segments = buildSyncDistribution(summary);

  return (
    <DonutChart
      title={title}
      subtitle={subtitle}
      segments={segments}
      totalLabel={totalLabel}
      emptyMessage="No synchronization records yet"
      loading={loading}
    />
  );
}
