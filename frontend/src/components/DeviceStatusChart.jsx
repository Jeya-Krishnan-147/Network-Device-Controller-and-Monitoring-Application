import DonutChart from './DonutChart.jsx';
import { buildStatusDistribution } from '../utils/dashboardUtils.js';

export default function DeviceStatusChart({ summary, loading }) {
  const segments = buildStatusDistribution(summary);

  return (
    <DonutChart
      title="Device Status Distribution"
      subtitle="Live Echo health status across registered devices"
      segments={segments}
      totalLabel="Total"
      emptyMessage="Register a device to view health distribution"
      loading={loading}
    />
  );
}
